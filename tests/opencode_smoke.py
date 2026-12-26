"""Compatibility check against an installed OpenCode V2, on loopback only."""

import argparse
import asyncio
import http.client
import json
import secrets
import sys
import tempfile
from contextlib import closing
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py_modules"))

from decky_opencode_lan.server import (
    check_server, launch, parse_pairing, request, terminate_child, verify_loopback, wait_ready,
)
from decky_opencode_lan.system import free_port, process_identity, stop_process


HOST = "127.0.0.1"


def expect(condition, message):
    if not condition:
        raise RuntimeError(message)


def browser_request(port, path, cookie=None):
    headers = {"Accept": "text/html"}
    if cookie:
        headers["Cookie"] = cookie
    with closing(http.client.HTTPConnection(HOST, port, timeout=2)) as connection:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        return (
            response.status, response.getheader("Set-Cookie"), response.getheader("Location"),
            response.getheader("Content-Type", ""),
        )


async def smoke(binary, home):
    await verify_loopback(binary, home)
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home),
        **{f"XDG_{key}_HOME": str(home / key.lower()) for key in ("CONFIG", "DATA", "STATE", "CACHE")},
    }
    first_port = free_port(HOST)
    password = secrets.token_urlsafe(32)
    first = await launch(binary, HOST, first_port, password, home, env)
    second = None
    try:
        await wait_ready(first, HOST, first_port, password)
        foreign_password = secrets.token_urlsafe(32)
        second_port = free_port(HOST)
        second = await launch(binary, HOST, second_port, foreign_password, home, env)
        await wait_ready(second, HOST, second_port, foreign_password)

        unauthorized, _ = request(HOST, first_port, "/api/pair", method="POST")
        expect(unauthorized in (401, 403), "Pairing was allowed without credentials.")
        status, body = request(HOST, first_port, "/api/pair", method="POST", password=password)
        code, expires = parse_pairing(status, body)
        expect(expires == 300, "The pairing code did not report a five-minute lifetime.")
        route = f"/auth/connect/{code}"
        expect(request(HOST, second_port, route)[0] == 401, "A pairing code worked on another instance.")
        status, set_cookie, location, _ = browser_request(first_port, route)
        expect(status in (302, 303), "The QR code did not redirect the browser.")
        if set_cookie:
            cookie = set_cookie.split(";", maxsplit=1)[0]
            expect(browser_request(first_port, "/api/info", cookie)[0] == 200, "The browser cookie did not authenticate.")
        else:
            expect(location == f"/#pair={code}", "OpenCode did not pass the pairing code to its web interface.")
            status, _, _, content_type = browser_request(first_port, "/")
            expect(status == 200 and content_type.startswith("text/html"), "The instance did not serve OpenCode Web.")
            status, body = request(HOST, first_port, route)
            expect(status == 200, "OpenCode Web could not redeem the pairing code.")
            token = json.loads(body).get("token")
            expect(isinstance(token, str) and token, "Redemption did not return a session token.")
            expect(request(HOST, first_port, "/api/info", password=token)[0] == 200, "The web session did not authenticate.")
        expect(request(HOST, first_port, route)[0] == 401, "The pairing link could be reused.")

        identity = process_identity(first.pid)
        expect(identity is not None, "Could not identify the managed process.")
        await stop_process(first.pid, identity)
        expect(not await check_server(HOST, first_port, first.pid, password), "The managed server is still reachable.")
        expect(await check_server(HOST, second_port, second.pid, foreign_password), "The other instance was affected.")
    finally:
        await terminate_child(first)
        if second:
            await terminate_child(second)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="path to the OpenCode V2 binary")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="decky-opencode-smoke-") as home:
        asyncio.run(smoke(args.binary.resolve(strict=True), Path(home)))
    print("OK: authentication, single-use link, web session, two instances, and independent shutdown.")
