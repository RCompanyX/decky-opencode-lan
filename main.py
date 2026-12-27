import asyncio
import fcntl
import logging
import os
from pathlib import Path

from decky_opencode_lan.server import Server
from decky_opencode_lan.system import UserError, invalid_path, private_directory, user_environment


logger = logging.getLogger(__name__)

ACTIONS = {
    "detect": Server.detect,
    "select_address": Server.select_address,
    "set_network_grace": Server.set_network_grace,
    "update_settings": Server.update_settings,
    "start": Server.start,
    "stop": Server.stop,
    "pairing_link": Server.pairing_link,
    "reveal_password": Server.reveal_password,
}


class Plugin:
    async def _main(self):
        self.server = None
        self.monitor = None
        self.lock_file = None
        self.closing = False
        self.operations = set()
        self.problem = "Starting the Decky backend."
        try:
            home, env = user_environment()
            settings = Path(os.environ["DECKY_PLUGIN_SETTINGS_DIR"])
            runtime = Path(os.environ["DECKY_PLUGIN_RUNTIME_DIR"])
            private_directory(runtime)
            self.lock_file = (runtime / "backend.lock").open("a", encoding="utf-8")
            try:
                fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise UserError("Another instance of the plugin backend is already managing OpenCode.") from error
            server = Server(home=home, env=env, settings=settings, runtime=runtime)
            await server.initialize()
            self.server = server
            if self.closing:
                await server.stop()
            else:
                self.monitor = asyncio.create_task(self._monitor())
        except UserError as error:
            self.problem = str(error)
            logger.error("The backend did not start: %s", error)
        except (OSError, ValueError, KeyError, TypeError) as error:
            logger.error("Could not load the plugin's private data (%s).", type(error).__name__)
            self.problem = "Could not load the plugin's private data."
        if self.server is None and self.lock_file:
            self.lock_file.close()
            self.lock_file = None

    async def _monitor(self):
        while True:
            await asyncio.sleep(2)
            try:
                await self.server.refresh()
            except Exception as error:
                message = "Could not verify the OpenCode process."
                if self.server.message != message:
                    logger.error("%s (%s)", message, type(error).__name__)
                self.server.state = "error"
                self.server.message = message

    async def _unload(self):
        # Never suspend here or in _uninstall. Decky 4.0.0 closes the plugin socket while
        # unloading, and its reader then spins and starves the event loop until SIGKILL.
        self.closing = True
        for operation in getattr(self, "operations", ()):
            operation.cancel()
        if getattr(self, "monitor", None):
            self.monitor.cancel()
        try:
            if getattr(self, "server", None):
                self.server.shutdown()
        finally:
            if getattr(self, "lock_file", None):
                self.lock_file.close()
                self.lock_file = None

    async def _uninstall(self):
        await self._unload()
        if getattr(self, "server", None):
            # Decky also uninstalls the old version when updating, so keep the settings.
            for path in (self.server.settings_path, self.server.record_path):
                invalid_path(path).unlink(missing_ok=True)

    async def get_status(self):
        server = getattr(self, "server", None)
        if server is None:
            return {
                "state": "unknown", "message": getattr(self, "problem", "Starting the Decky backend."),
                "addresses": [], "selected": None, "managed": False, "version": None, "url": None, "instance": None,
            }
        return server.status()

    async def get_settings(self):
        if getattr(self, "server", None) is None:
            return {"ok": False, "message": "The backend is not available yet."}
        return {"ok": True, "value": self.server.settings}

    async def update_settings(self, binary, port):
        return await self._action("update_settings", binary, port)

    async def set_network_grace(self, enabled):
        return await self._action("set_network_grace", enabled)

    async def detect_opencode(self):
        return await self._action("detect")

    async def select_address(self, interface, host):
        return await self._action("select_address", interface, host)

    async def start_server(self, interface, host):
        return await self._action("start", interface, host)

    async def stop_server(self):
        return await self._action("stop")

    async def get_pairing_link(self, instance):
        return await self._action("pairing_link", instance)

    async def reveal_access_password(self, instance):
        return await self._action("reveal_password", instance)

    async def _action(self, action, *args):
        if getattr(self, "server", None) is None or self.closing:
            return {"ok": False, "message": "The OpenCode backend is not available."}
        if not isinstance(action, str) or action not in ACTIONS:
            return {"ok": False, "message": "Unknown action."}
        operation = asyncio.ensure_future(ACTIONS[action](self.server, *args))
        # Unloading cancels pending work, except a stop, which must finish.
        if action != "stop":
            self.operations.add(operation)
            operation.add_done_callback(self.operations.discard)
        try:
            return {"ok": True, "value": await operation}
        except asyncio.CancelledError:
            if not self.closing:
                raise
            return {"ok": False, "message": "The plugin is closing."}
        except UserError as error:
            return {"ok": False, "message": str(error)}
        except (OSError, TimeoutError, TypeError, ValueError) as error:
            logger.error("The %s operation failed (%s).", action, type(error).__name__)
            return {"ok": False, "message": "Could not complete the operation. Check your network and OpenCode."}
