import asyncio
import base64
import http.client
import json
import logging
import os
import re
import secrets
import shutil
import signal
import tempfile
import time
from contextlib import closing

from .system import (
    Address, UserError, child_pids, find_binary, free_port, is_private_ip, list_addresses,
    private_directory, process_identity, read_version, set_aside, stop_process,
    stop_processes_blocking, validate_settings, write_json,
)


logger = logging.getLogger(__name__)
MAX_FAILURES = 3
GRACE_SECONDS = 20


class UnprotectedServer(UserError):
    """The API answered a request that carried no credentials."""


def request(host, port, path, *, method="GET", password=None):
    headers = {"Accept": "application/json"}
    if password is not None:
        auth = base64.b64encode(f"opencode:{password}".encode()).decode("ascii")
        headers["Authorization"] = f"Basic {auth}"
    with closing(http.client.HTTPConnection(host, port, timeout=1)) as connection:
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        return response.status, response.read(64 * 1024)


async def check_server(host, port, pid, password):
    try:
        status, _ = await asyncio.to_thread(request, host, port, "/api/info")
        if 200 <= status < 300:
            raise UnprotectedServer("The server allowed unauthenticated access.")
        if status != 401:
            raise UserError("The server did not reject unauthenticated access.")
        status, body = await asyncio.to_thread(request, host, port, "/api/info", password=password)
        if status == 503:
            return False  # OpenCode is listening but has not finished starting.
        if status == 200 and json.loads(body).get("pid") == pid:
            return True
        raise UserError("The API does not belong to the OpenCode instance started by Decky.")
    except (OSError, http.client.HTTPException):
        return False
    except (ValueError, AttributeError) as error:
        raise UserError("OpenCode returned an unsupported status response.") from error


async def launch(binary, host, port, password, home, env):
    env = {**env, "OPENCODE_PASSWORD": password}
    env.pop("OPENCODE_SERVER_PASSWORD", None)
    env.pop("OPENCODE_SERVER_USERNAME", None)
    return await asyncio.create_subprocess_exec(
        str(binary), "serve", "--hostname", host, "--port", str(port),
        env=env, cwd=home, start_new_session=True,
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )


async def wait_ready(process, host, port, password):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if process.returncode is not None:
            raise UserError("OpenCode exited during startup. Check the executable and port.")
        if await check_server(host, port, process.pid, password):
            return
        await asyncio.sleep(0.2)
    raise UserError("OpenCode did not respond in time.")


async def terminate_child(process):
    if process.returncode is not None:
        return
    try:
        process.terminate()
        # Decky kills the backend five seconds after asking it to unload.
        await asyncio.wait_for(process.wait(), timeout=3)
    except asyncio.CancelledError:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        raise
    except TimeoutError:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        await asyncio.wait_for(process.wait(), timeout=2)
    except ProcessLookupError:
        await process.wait()


async def verify_loopback(binary, runtime):
    # Verify the auth contract without using the user's session database or binding to LAN.
    with tempfile.TemporaryDirectory(prefix="probe-", dir=runtime) as home:
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": home, "XDG_DATA_HOME": f"{home}/data", "XDG_STATE_HOME": f"{home}/state",
            "XDG_CONFIG_HOME": f"{home}/config", "XDG_CACHE_HOME": f"{home}/cache",
            "OPENCODE_DB": ":memory:",
        }
        password = secrets.token_urlsafe(32)
        port = free_port("127.0.0.1")
        process = await launch(binary, "127.0.0.1", port, password, home, env)
        try:
            await wait_ready(process, "127.0.0.1", port, password)
        finally:
            await terminate_child(process)


def parse_pairing(status, body):
    if status in {404, 405, 501}:
        raise UserError("This version does not support web pairing. Use manual sign-in.")
    if status != 200:
        raise UserError("OpenCode could not create a pairing link.")
    try:
        data = json.loads(body)
        code = data["code"]
        seconds = data["expires_in"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", code) or type(seconds) is not int or not 1 <= seconds <= 300:
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise UserError("OpenCode returned an unsupported pairing link. Use manual sign-in.") from error
    return code, seconds


class Server:
    def __init__(self, *, home, env, settings, runtime):
        self.home = home
        self.env = env
        self.settings_path = settings / "settings.json"
        self.runtime = runtime
        self.record_path = runtime / "server.json"
        self.lock = asyncio.Lock()
        self.settings = {"binary": "", "port": 4096, "network_grace": False, "address": None}
        self.binary = None
        self.version = None
        self.active = None
        self.state = "unknown"
        self.message = None
        self.addresses = []
        self.notices = []
        self.network_failures = 0
        self.api_failures = 0
        self.silent_checks = 0
        self.missing_since = None

    def load_settings(self):
        if not self.settings_path.exists():
            return
        try:
            saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
            validate_settings(saved["binary"], saved["port"])
            address = saved.get("address")
            if not (
                isinstance(address, dict) and isinstance(address.get("interface"), str)
                and is_private_ip(address.get("ip"))
            ):
                address = None
            self.settings = {
                "binary": saved["binary"], "port": saved["port"],
                "network_grace": saved.get("network_grace") is True,
                "address": address and {"interface": address["interface"], "ip": address["ip"]},
            }
        except (UserError, ValueError, KeyError, TypeError):
            set_aside(self.settings_path)
            self.notices.append("The saved settings were damaged and have been reset.")
            logger.warning("Damaged settings were set aside; using defaults.")

    def load_record(self):
        if not self.record_path.exists():
            return
        try:
            record = json.loads(self.record_path.read_text(encoding="utf-8"))
            validate_settings("", record["port"])
            if (
                not is_private_ip(record["ip"]) or not isinstance(record["interface"], str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", record["password"])
                or type(record["pid"]) is not int or record["pid"] < 2
                or not isinstance(record["identity"], dict)
            ):
                raise UserError("The saved process record is invalid.")
        except (UserError, ValueError, KeyError, TypeError):
            set_aside(self.record_path)
            self.notices.append(
                "The saved process record was damaged. A previous OpenCode server may still be running."
            )
            logger.warning("A damaged process record was set aside; a previous server may still be running.")
            return
        if process_identity(record["pid"]) == record["identity"]:
            self.active = record
            logger.info("Recovered the managed OpenCode process.")
        else:
            self.record_path.unlink()

    async def initialize(self):
        private_directory(self.settings_path.parent)
        private_directory(self.runtime)
        self.remove_probes()
        self.load_settings()
        self.load_record()
        await self.identify()
        await self.refresh()

    async def identify(self):
        self.binary = find_binary(self.settings["binary"], self.home)
        self.version = await read_version(self.binary, self.home, self.env) if self.binary else None
        if self.active is None:
            self.idle()

    def idle(self, message=None):
        if self.binary is None:
            self.state = "not_installed"
            self.message = "OpenCode not found. Check the path in Settings."
        elif self.version is None:
            self.state = "unverified"
            self.message = "Could not read the OpenCode version. Try finding it again."
        elif not self.version.startswith("2."):
            self.state = "unsupported"
            self.message = "This plugin requires a compatible OpenCode V2 executable."
        else:
            self.state = "stopped"
            self.message = message

    def status(self):
        active = self.active
        return {
            "state": self.state, "version": self.version,
            "message": " ".join(filter(None, (self.message, *self.notices))) or None,
            "addresses": [choice._asdict() for choice in self.addresses],
            "selected": self.settings["address"],
            "managed": active is not None,
            "url": self.origin(active) if active and self.state == "running" else None,
            "instance": self.instance(active) if active else None,
        }

    @staticmethod
    def origin(record):
        return f"http://{record['ip']}:{record['port']}"

    @staticmethod
    def instance(record):
        return f"{record['pid']}:{record['identity']['start']}"

    def within_grace(self, selected):
        # A different address on the same interface means another network, so do not wait.
        if not self.settings["network_grace"] or any(
            address.interface == selected.interface for address in self.addresses
        ):
            return False
        now = time.monotonic()
        if self.missing_since is None:
            self.missing_since = now
            logger.warning("The selected address disappeared; waiting up to %d s.", GRACE_SECONDS)
        return now - self.missing_since < GRACE_SECONDS

    async def refresh(self):
        async with self.lock:
            try:
                addresses = await list_addresses()
            except UserError:
                self.network_failures += 1
                if self.network_failures == 1:
                    logger.warning("Could not list the network interfaces.")
                if self.active and self.network_failures < MAX_FAILURES:
                    return
                self.addresses = []
                if self.active:
                    logger.error("Stopping OpenCode: its network could not be verified.")
                    await self.stop_locked()
                    self.idle("The server was stopped because its network could not be verified.")
                return
            self.network_failures = 0
            self.addresses = addresses
            if self.active is None:
                return
            active = self.active
            if process_identity(active["pid"]) != active["identity"]:
                logger.warning("The managed OpenCode process exited.")
                self.clear_record()
                self.idle("The managed OpenCode instance exited.")
                return
            selected = Address(active["interface"], active["ip"])
            if selected not in self.addresses:
                if self.within_grace(selected):
                    self.state = "waiting"
                    self.message = (
                        f"The network is unavailable. OpenCode stops if it is not back within {GRACE_SECONDS} s."
                    )
                    return
                logger.warning("Stopping OpenCode: the selected address is no longer available.")
                await self.stop_locked()
                self.idle("The selected address is no longer available. Select a network again.")
                return
            self.missing_since = None
            try:
                if await check_server(active["ip"], active["port"], active["pid"], active["password"]):
                    if self.state != "running":
                        logger.info("The OpenCode API is responding.")
                    self.state = "running"
                    self.message = None
                    self.silent_checks = 0
                else:
                    self.silent_checks += 1
                    # One slow answer must not hide the link or the QR code.
                    if self.state == "running" and self.silent_checks < MAX_FAILURES:
                        self.api_failures = 0
                        return
                    if self.state != "error":
                        logger.warning("The OpenCode API is not responding.")
                    self.state = "error"
                    self.message = "OpenCode is still running, but its API is not responding."
                self.api_failures = 0
            except UserError as error:
                self.api_failures += 1
                logger.warning("OpenCode status check failed: %s", error)
                if not isinstance(error, UnprotectedServer) and self.api_failures < MAX_FAILURES:
                    return
                logger.error("Stopping OpenCode after the failed status check.")
                await self.stop_locked()
                self.state = "error"
                self.message = str(error)

    async def detect(self):
        async with self.lock:
            if self.active is None:
                await self.identify()

    async def select_address(self, interface, host):
        async with self.lock:
            if self.active or not isinstance(host, str) or (interface, host) not in self.addresses:
                raise UserError("That address is no longer available. Check your network.")
            settings = {**self.settings, "address": {"interface": interface, "ip": host}}
            write_json(self.settings_path, settings)
            self.settings = settings

    async def set_network_grace(self, enabled):
        async with self.lock:
            if not isinstance(enabled, bool):
                raise UserError("The network option must be on or off.")
            settings = {**self.settings, "network_grace": enabled}
            write_json(self.settings_path, settings)
            self.settings = settings
            return self.settings

    async def update_settings(self, binary, port):
        async with self.lock:
            if self.active:
                raise UserError("Stop the server before changing its settings.")
            validate_settings(binary, port)
            settings = {**self.settings, "binary": binary, "port": port}
            write_json(self.settings_path, settings)
            self.settings = settings
            self.notices.clear()
            await self.identify()
            return self.settings

    async def start(self, interface, host):
        async with self.lock:
            if self.active:
                raise UserError("The plugin is already managing an OpenCode process.")
            await self.identify()
            if self.state != "stopped":
                raise UserError(self.message)
            if not isinstance(interface, str) or not is_private_ip(host):
                raise UserError("Select an IPv4 address on a trusted network.")
            port = self.settings["port"]
            self.state = "starting"
            self.message = None
            logger.info("Starting OpenCode %s on %s, port %d.", self.version, interface, port)
            process = None
            try:
                if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
                    raise UserError("This Decky environment cannot safely identify the OpenCode process.")
                os.close(os.pidfd_open(os.getpid()))
                self.addresses = await list_addresses()
                if Address(interface, host) not in self.addresses:
                    raise UserError("That address is no longer available. Check your network.")
                free_port(host, port)
                await verify_loopback(self.binary, self.runtime)
                if Address(interface, host) not in await list_addresses():
                    raise UserError("The network changed during startup.")
                password = secrets.token_urlsafe(32)
                process = await launch(self.binary, host, port, password, self.home, self.env)
                identity = process_identity(process.pid)
                if identity is None:
                    raise UserError("Could not identify the OpenCode instance.")
                record = {
                    "pid": process.pid, "identity": identity, "interface": interface,
                    "ip": host, "port": port, "password": password,
                }
                write_json(self.record_path, record)
                self.active = record
                await wait_ready(process, host, port, password)
                if process_identity(process.pid) != identity:
                    raise UserError("The executable changed during startup. Use the native OpenCode binary.")
                self.state = "running"
                self.message = None
                self.notices.clear()
                logger.info("OpenCode is running.")
            except (Exception, asyncio.CancelledError) as error:
                self.state = "error"
                self.message = str(error) if isinstance(error, UserError) else "Could not start OpenCode."
                logger.error("OpenCode did not start: %s (%s)", self.message, type(error).__name__)
                if process is not None:
                    await terminate_child(process)
                    self.clear_record()
                raise

    def clear_record(self):
        self.record_path.unlink(missing_ok=True)
        self.active = None
        self.network_failures = 0
        self.api_failures = 0
        self.silent_checks = 0
        self.missing_since = None

    async def stop_locked(self):
        if self.active:
            self.state = "stopping"
            try:
                await stop_process(self.active["pid"], self.active["identity"])
                self.clear_record()
                logger.info("OpenCode stopped.")
            except (UserError, OSError):
                logger.error("Could not confirm that OpenCode stopped.")
                self.state = "error"
                self.message = "Could not confirm that OpenCode stopped."
                raise
        self.idle()

    async def stop(self):
        async with self.lock:
            await self.stop_locked()

    def remove_probes(self):
        for path in self.runtime.glob("probe-*"):
            shutil.rmtree(path, ignore_errors=True)

    def shutdown(self):
        """Stop everything this backend started, without yielding to the event loop."""
        targets = {pid: process_identity(pid) for pid in child_pids()}
        if self.active:
            # A recovered server is not a child. For children, a launcher may have changed "exe".
            targets.setdefault(self.active["pid"], self.active["identity"])
        if stop_processes_blocking(targets):
            self.clear_record()
            self.idle()
            logger.info("The backend closed with no OpenCode processes left.")
        else:
            logger.error("Could not confirm that OpenCode stopped.")
        self.remove_probes()

    async def ready_instance(self, instance):
        active = self.active
        if (
            self.state != "running" or not active or instance != self.instance(active)
            or process_identity(active["pid"]) != active["identity"]
            or Address(active["interface"], active["ip"]) not in await list_addresses()
        ):
            raise UserError("The server or network has changed. Refresh the panel.")
        return active

    async def pairing_link(self, instance):
        async with self.lock:
            active = await self.ready_instance(instance)
            if not await check_server(active["ip"], active["port"], active["pid"], active["password"]):
                raise UserError("OpenCode is not responding. Try again.")
            issued_at = time.time()
            status, body = await asyncio.to_thread(
                request, active["ip"], active["port"], "/api/pair",
                method="POST", password=active["password"],
            )
            code, seconds = parse_pairing(status, body)
            return {"url": f"{self.origin(active)}/auth/connect/{code}",
                    "expiresAt": int((issued_at + seconds) * 1000), "instance": instance}

    async def reveal_password(self, instance):
        async with self.lock:
            active = await self.ready_instance(instance)
            return active["password"]
