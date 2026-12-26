import asyncio
import ipaddress
import json
import os
import pwd
import re
import signal
import socket
import tempfile
from pathlib import Path
from typing import NamedTuple


PRIVATE_NETWORKS = tuple(
    ipaddress.IPv4Network(prefix)
    for prefix in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


class UserError(Exception):
    """A fixed message that can be shown without exposing process data."""


class Address(NamedTuple):
    interface: str
    ip: str


def user_environment():
    uid = os.geteuid()
    account = pwd.getpwuid(uid)
    expected_user = os.environ.get("DECKY_USER", account.pw_name)
    if uid == 0 or account.pw_name != expected_user:
        raise UserError("Decky debe ejecutar el backend como su usuario de SteamOS, sin root.")
    home = Path(os.environ.get("DECKY_USER_HOME", account.pw_dir))
    env = os.environ.copy()
    env.update(HOME=str(home), USER=account.pw_name, LOGNAME=account.pw_name)
    env["PATH"] = os.pathsep.join(map(str, (
        home / ".opencode/bin", home / ".local/bin", "/usr/local/bin", "/usr/bin", "/bin",
    )))
    return home, env


def find_binary(configured, home):
    if configured:
        candidates = [Path(configured)]
    else:
        candidates = [
            home / ".opencode/bin/opencode", home / ".local/bin/opencode",
            Path("/usr/local/bin/opencode"), Path("/usr/bin/opencode"),
        ]
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


async def capture(args, *, cwd=None, env=None):
    process = await asyncio.create_subprocess_exec(
        *args, cwd=cwd, env=env, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=3)
        if process.returncode == 0:
            return stdout
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
    return b""


async def read_version(binary, home, env):
    try:
        output = await capture((str(binary), "--version"), cwd=home, env=env)
    except (OSError, TimeoutError):
        return None
    match = re.fullmatch(rb"(?:opencode\s+v?|v)?(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.+-]+)?)", output.strip())
    return match[1].decode("ascii") if match else None


def is_private_ip(value):
    if not isinstance(value, str):
        return False
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return any(address in network for network in PRIVATE_NETWORKS)


def parse_addresses(links):
    candidates = []
    for link in links:
        if "LOOPBACK" in link.get("flags", ()) or link.get("operstate") in {"DOWN", "LOWERLAYERDOWN"}:
            continue
        for info in link.get("addr_info", ()):
            address = info.get("local")
            if info.get("scope") == "global" and is_private_ip(address):
                candidates.append(Address(link["ifname"], address))
    return sorted(set(candidates))


async def list_addresses():
    try:
        raw = await capture(("/usr/bin/ip", "-j", "-4", "address", "show", "up"))
        return parse_addresses(json.loads(raw))
    except (OSError, TimeoutError, ValueError, TypeError, KeyError, AttributeError) as error:
        raise UserError("No se pudieron consultar las interfaces IPv4 de SteamOS.") from error


def validate_settings(binary, port):
    if (
        not isinstance(binary, str) or len(binary) > 4096 or "\0" in binary
        or (binary and not Path(binary).is_absolute())
    ):
        raise UserError("Introduce una ruta absoluta a OpenCode o déjala vacía.")
    if type(port) is not int or not 1024 <= port <= 65535:
        raise UserError("El puerto debe estar entre 1024 y 65535.")


def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or path.stat().st_uid != os.geteuid():
        raise UserError("Decky no tiene un directorio de datos privado válido.")
    path.chmod(0o700)


def write_json(path, value):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".decky-opencode-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(value, file)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def free_port(host, port=0):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((host, port))
            return listener.getsockname()[1]
    except OSError as error:
        raise UserError("No se puede usar esa IP y puerto. Comprueba la red o cambia el puerto.") from error


def process_identity(pid):
    if type(pid) is not int or pid < 2:
        return None
    process = Path("/proc") / str(pid)
    try:
        if process.stat().st_uid != os.geteuid():
            return None
        fields = (process / "stat").read_text().rsplit(")", maxsplit=1)[1].split()
        if fields[0] in {"Z", "X"}:
            return None
        return {
            "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "start": fields[19],
            "exe": os.readlink(process / "exe"),
        }
    except (FileNotFoundError, ProcessLookupError):
        return None


async def stop_process(pid, identity):
    try:
        handle = os.pidfd_open(pid)
    except ProcessLookupError:
        return
    try:
        if process_identity(pid) != identity:
            return
        signal.pidfd_send_signal(handle, signal.SIGTERM)
        for _ in range(30):
            if process_identity(pid) != identity:
                return
            await asyncio.sleep(0.1)
        signal.pidfd_send_signal(handle, signal.SIGKILL)
        for _ in range(10):
            if process_identity(pid) != identity:
                return
            await asyncio.sleep(0.1)
        raise UserError("No se pudo confirmar la parada de OpenCode.")
    except ProcessLookupError:
        return
    finally:
        os.close(handle)
