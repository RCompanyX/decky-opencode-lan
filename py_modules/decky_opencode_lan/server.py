import asyncio
import base64
import http.client
import json
import os
import re
import secrets
import signal
import tempfile
import time
from contextlib import closing

from .system import (
    Address, UserError, find_binary, free_port, is_private_ip, list_addresses,
    private_directory, process_identity, read_version, stop_process,
    validate_settings, write_json,
)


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
        if status != 401:
            raise UserError("El servidor no rechazó el acceso sin credenciales.")
        status, body = await asyncio.to_thread(request, host, port, "/api/info", password=password)
        if status == 200 and json.loads(body).get("pid") == pid:
            return True
        raise UserError("La API no corresponde a la instancia de OpenCode iniciada por Decky.")
    except (OSError, http.client.HTTPException):
        return False
    except (ValueError, AttributeError) as error:
        raise UserError("OpenCode devolvió una respuesta de estado incompatible.") from error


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
            raise UserError("OpenCode terminó durante el arranque. Comprueba el binario y el puerto.")
        if await check_server(host, port, process.pid, password):
            return
        await asyncio.sleep(0.2)
    raise UserError("OpenCode no respondió a tiempo.")


async def terminate_child(process):
    if process.returncode is not None:
        return
    try:
        process.terminate()
        await asyncio.wait_for(process.wait(), timeout=4)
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
        raise UserError("Esta versión no admite el emparejamiento web. Usa el acceso manual.")
    if status != 200:
        raise UserError("OpenCode no pudo emitir el enlace de emparejamiento.")
    try:
        data = json.loads(body)
        code = data["code"]
        seconds = data["expires_in"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", code) or type(seconds) is not int or not 1 <= seconds <= 300:
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise UserError("OpenCode devolvió un enlace incompatible. Usa el acceso manual.") from error
    return code, seconds


class Server:
    def __init__(self, *, home, env, settings, runtime):
        self.home = home
        self.env = env
        self.settings_path = settings / "settings.json"
        self.runtime = runtime
        self.record_path = runtime / "server.json"
        self.lock = asyncio.Lock()
        self.settings = {"binary": "", "port": 4096}
        self.binary = None
        self.version = None
        self.active = None
        self.state = "unknown"
        self.message = None
        self.addresses = []

    async def initialize(self):
        private_directory(self.settings_path.parent)
        private_directory(self.runtime)
        if self.settings_path.exists():
            saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
            validate_settings(saved["binary"], saved["port"])
            self.settings = saved
        if self.record_path.exists():
            record = json.loads(self.record_path.read_text(encoding="utf-8"))
            validate_settings("", record["port"])
            if (
                not is_private_ip(record["ip"]) or not isinstance(record["interface"], str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", record["password"])
                or type(record["pid"]) is not int or record["pid"] < 2
                or not isinstance(record["identity"], dict)
            ):
                raise UserError("El registro del último proceso de Decky no es válido.")
            if process_identity(record["pid"]) == record["identity"]:
                self.active = record
            else:
                self.record_path.unlink()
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
            self.message = "OpenCode no encontrado. Revisa la ruta en Configuración."
        elif not self.version or not self.version.startswith("2."):
            self.state = "unsupported"
            self.message = "Esta versión del plugin requiere un binario OpenCode V2 compatible."
        else:
            self.state = "stopped"
            self.message = message

    def status(self):
        active = self.active
        return {
            "state": self.state, "version": self.version, "message": self.message,
            "addresses": [choice._asdict() for choice in self.addresses],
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

    async def refresh(self):
        async with self.lock:
            try:
                addresses = await list_addresses()
            except UserError:
                self.addresses = []
                if self.active:
                    await self.stop_locked()
                    self.idle("Se apagó el servidor porque no se pudo verificar su red.")
                return
            self.addresses = addresses
            if self.active is None:
                return
            active = self.active
            if process_identity(active["pid"]) != active["identity"]:
                self.clear_record()
                self.idle("La instancia gestionada de OpenCode terminó.")
                return
            if Address(active["interface"], active["ip"]) not in self.addresses:
                await self.stop_locked()
                self.idle("La dirección seleccionada ya no está disponible. Selecciona la red de nuevo.")
                return
            try:
                if await check_server(active["ip"], active["port"], active["pid"], active["password"]):
                    self.state = "running"
                    self.message = None
                else:
                    self.state = "error"
                    self.message = "El proceso sigue abierto, pero la API no responde."
            except UserError as error:
                await self.stop_locked()
                self.state = "error"
                self.message = str(error)

    async def update_settings(self, binary, port):
        async with self.lock:
            if self.active:
                raise UserError("Apaga el servidor antes de cambiar la configuración.")
            validate_settings(binary, port)
            settings = {"binary": binary, "port": port}
            write_json(self.settings_path, settings)
            self.settings = settings
            await self.identify()
            return self.settings

    async def start(self, interface, host):
        async with self.lock:
            if self.active:
                raise UserError("Ya hay un proceso gestionado por el plugin.")
            await self.identify()
            if self.state != "stopped":
                raise UserError(self.message)
            if not isinstance(interface, str) or not is_private_ip(host):
                raise UserError("Selecciona una dirección IPv4 de una red de confianza.")
            port = self.settings["port"]
            self.state = "starting"
            process = None
            try:
                if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
                    raise UserError("El entorno de Decky no permite identificar el proceso de forma segura.")
                os.close(os.pidfd_open(os.getpid()))
                self.addresses = await list_addresses()
                if Address(interface, host) not in self.addresses:
                    raise UserError("Esa dirección ya no está disponible. Revisa la red.")
                free_port(host, port)
                await verify_loopback(self.binary, self.runtime)
                if Address(interface, host) not in await list_addresses():
                    raise UserError("La red cambió durante el arranque.")
                password = secrets.token_urlsafe(32)
                process = await launch(self.binary, host, port, password, self.home, self.env)
                identity = process_identity(process.pid)
                if identity is None:
                    raise UserError("No se pudo identificar la instancia de OpenCode.")
                record = {
                    "pid": process.pid, "identity": identity, "interface": interface,
                    "ip": host, "port": port, "password": password,
                }
                write_json(self.record_path, record)
                self.active = record
                await wait_ready(process, host, port, password)
                if process_identity(process.pid) != identity:
                    raise UserError("El ejecutable cambió durante el arranque. Usa el binario nativo de OpenCode.")
                self.state = "running"
                self.message = None
            except (Exception, asyncio.CancelledError) as error:
                self.state = "error"
                self.message = str(error) if isinstance(error, UserError) else "No se pudo arrancar OpenCode."
                if process is not None:
                    await terminate_child(process)
                    self.clear_record()
                raise

    def clear_record(self):
        self.record_path.unlink(missing_ok=True)
        self.active = None

    async def stop_locked(self):
        if self.active:
            self.state = "stopping"
            try:
                await stop_process(self.active["pid"], self.active["identity"])
                self.clear_record()
            except (UserError, OSError):
                self.state = "error"
                self.message = "No se pudo confirmar la parada de OpenCode."
                raise
        self.idle()

    async def stop(self):
        async with self.lock:
            await self.stop_locked()

    async def ready_instance(self, instance):
        active = self.active
        if (
            self.state != "running" or not active or instance != self.instance(active)
            or process_identity(active["pid"]) != active["identity"]
            or Address(active["interface"], active["ip"]) not in await list_addresses()
        ):
            raise UserError("El servidor o la red han cambiado. Actualiza el panel.")
        return active

    async def pairing_link(self, instance):
        async with self.lock:
            active = await self.ready_instance(instance)
            if not await check_server(active["ip"], active["port"], active["pid"], active["password"]):
                raise UserError("OpenCode no responde. Vuelve a intentarlo.")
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
