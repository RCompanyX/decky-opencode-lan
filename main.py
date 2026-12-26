import asyncio
import fcntl
import os
from pathlib import Path

from decky_opencode_lan.server import Server
from decky_opencode_lan.system import UserError, private_directory, user_environment


ACTIONS = {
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
        self.problem = "Preparando el backend de Decky."
        try:
            home, env = user_environment()
            settings = Path(os.environ["DECKY_PLUGIN_SETTINGS_DIR"])
            runtime = Path(os.environ["DECKY_PLUGIN_RUNTIME_DIR"])
            private_directory(runtime)
            self.lock_file = (runtime / "backend.lock").open("a", encoding="utf-8")
            try:
                fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise UserError("Otra instancia del backend ya gestiona OpenCode.") from error
            server = Server(home=home, env=env, settings=settings, runtime=runtime)
            await server.initialize()
            self.server = server
            if self.closing:
                await server.stop()
            else:
                self.monitor = asyncio.create_task(self._monitor())
        except UserError as error:
            self.problem = str(error)
        except (OSError, ValueError, KeyError, TypeError):
            self.problem = "No se pudieron cargar los datos privados del plugin."
        if self.server is None and self.lock_file:
            self.lock_file.close()
            self.lock_file = None

    async def _monitor(self):
        while True:
            await asyncio.sleep(2)
            try:
                await self.server.refresh()
            except (UserError, OSError):
                self.server.state = "error"
                self.server.message = "No se pudo verificar el proceso de OpenCode."

    async def _unload(self):
        self.closing = True
        if getattr(self, "monitor", None):
            self.monitor.cancel()
            try:
                await self.monitor
            except asyncio.CancelledError:
                pass
        try:
            if getattr(self, "server", None):
                await self.server.stop()
        finally:
            if getattr(self, "lock_file", None):
                self.lock_file.close()
                self.lock_file = None

    async def _uninstall(self):
        await self._unload()
        if getattr(self, "server", None):
            self.server.settings_path.unlink(missing_ok=True)

    async def get_status(self):
        server = getattr(self, "server", None)
        if server is None:
            return {
                "state": "unknown", "message": getattr(self, "problem", "Preparando el backend de Decky."),
                "addresses": [], "managed": False, "version": None, "url": None, "instance": None,
            }
        return server.status()

    async def get_settings(self):
        if getattr(self, "server", None) is None:
            return {"ok": False, "message": "El backend todavía no está disponible."}
        return {"ok": True, "value": self.server.settings}

    async def update_settings(self, binary, port):
        return await self._action("update_settings", binary, port)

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
            return {"ok": False, "message": "El backend de OpenCode no está disponible."}
        if not isinstance(action, str) or action not in ACTIONS:
            return {"ok": False, "message": "Acción desconocida."}
        try:
            value = await ACTIONS[action](self.server, *args)
            return {"ok": True, "value": value}
        except UserError as error:
            return {"ok": False, "message": str(error)}
        except (OSError, TimeoutError, TypeError, ValueError):
            return {"ok": False, "message": "La operación no pudo completarse. Revisa la red y OpenCode."}
