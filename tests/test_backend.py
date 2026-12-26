import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py_modules"))

from decky_opencode_lan import server, system


class ValidationTests(unittest.TestCase):
    def test_allowed_addresses(self):
        links = [
            {"ifname": "wifi-test", "flags": ["UP"], "addr_info": [
                {"local": "192.168.4.2", "scope": "global"},
                {"local": "169.254.1.1", "scope": "link"},
                {"local": "203.0.113.1", "scope": "global"},
            ]},
            {"ifname": "lo", "flags": ["UP", "LOOPBACK"], "addr_info": [
                {"local": "127.0.0.1", "scope": "host"},
            ]},
            {"ifname": "down-test", "operstate": "DOWN", "addr_info": [
                {"local": "10.0.0.2", "scope": "global"},
            ]},
        ]
        self.assertEqual(system.parse_addresses(links), [system.Address("wifi-test", "192.168.4.2")])

    def test_rpc_input_validation(self):
        system.validate_settings("", 4096)
        system.validate_settings("/example/bin/opencode", 1024)
        for binary, port in [("opencode", 4096), ("/a\0b", 4096), ("", True), ("", 65536), ("", 80)]:
            with self.subTest(binary=binary, port=port), self.assertRaises(system.UserError):
                system.validate_settings(binary, port)

    def test_pairing_contract(self):
        code = "fixture_example_code"
        self.assertEqual(server.parse_pairing(200, json.dumps({"code": code, "expires_in": 300})), (code, 300))
        invalid = [
            {"code": "https://example.test/", "expires_in": 300},
            {"code": code, "expires_in": True},
            {"code": code, "expires_in": 301},
        ]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(system.UserError):
                server.parse_pairing(200, json.dumps(data))
        with self.assertRaisesRegex(system.UserError, "manual sign-in"):
            server.parse_pairing(404, b"")


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.manager = server.Server(home=root, env={}, settings=root / "settings", runtime=root / "runtime")
        for folder in (self.manager.settings_path.parent, self.manager.runtime):
            folder.mkdir(mode=0o700)
        self.address = system.Address("wifi-test", "192.168.4.2")
        self.identity = {"boot": "fixture", "start": "123", "exe": "/example/bin/opencode"}

    async def test_health_rejects_unprotected_or_wrong_instance(self):
        for responses in [[(200, b"{}")], [(401, b""), (200, b'{"pid":35}')]]:
            with self.subTest(responses=responses):
                with patch.object(server, "request", side_effect=responses) as request:
                    with self.assertRaises(system.UserError):
                        await server.check_server(self.address.ip, 4096, 44, "fixture-secret")
                    self.assertNotIn("password", request.call_args_list[0].kwargs)

    async def test_start_is_serialized_and_stop_clears_record(self):
        process = type("Process", (), {"pid": 44})()
        with (
            patch.object(server, "list_addresses", AsyncMock(return_value=[self.address])),
            patch.object(server, "find_binary", return_value=Path("/example/bin/opencode")),
            patch.object(server, "read_version", AsyncMock(return_value="2.6.7")),
            patch.object(server, "free_port", return_value=4096),
            patch.object(server, "verify_loopback", AsyncMock()),
            patch.object(server, "launch", AsyncMock(return_value=process)) as launch,
            patch.object(server, "wait_ready", AsyncMock()),
            patch.object(server, "process_identity", return_value=self.identity),
            patch.object(server, "stop_process", AsyncMock()) as stop,
        ):
            outcomes = await asyncio.gather(
                self.manager.start(*self.address), self.manager.start(*self.address), return_exceptions=True,
            )
            self.assertIsNone(outcomes[0])
            self.assertIsInstance(outcomes[1], system.UserError)
            launch.assert_awaited_once()
            self.assertEqual(self.manager.record_path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("password", self.manager.status())
            await self.manager.stop()
            stop.assert_awaited_once_with(44, self.identity)
            self.assertFalse(self.manager.record_path.exists())

    async def test_network_loss_stops_only_owned_instance(self):
        self.manager.binary = Path("/example/bin/opencode")
        self.manager.version = "2.6.7"
        self.manager.active = {
            "pid": 44, "identity": self.identity, "interface": self.address.interface, "ip": self.address.ip,
            "port": 4096, "password": "fixture-secret",
        }
        with (
            patch.object(server, "list_addresses", AsyncMock(return_value=[])),
            patch.object(server, "process_identity", return_value=self.identity),
            patch.object(server, "stop_process", AsyncMock()) as stop,
        ):
            await self.manager.refresh()
            stop.assert_awaited_once_with(44, self.identity)
            self.assertIsNone(self.manager.status()["url"])
            self.assertEqual(self.manager.state, "stopped")

    async def test_backend_restart_recovers_running_instance(self):
        system.write_json(self.manager.record_path, {
            "pid": 44, "identity": self.identity, "interface": self.address.interface, "ip": self.address.ip,
            "port": 4096, "password": "x" * 43,
        })
        with (
            patch.object(server, "find_binary", return_value=Path("/example/bin/opencode")),
            patch.object(server, "read_version", AsyncMock(return_value="2.6.7")),
            patch.object(server, "list_addresses", AsyncMock(return_value=[self.address])),
            patch.object(server, "process_identity", return_value=self.identity),
            patch.object(server, "check_server", AsyncMock(return_value=True)),
            patch.object(server, "launch", AsyncMock()) as launch,
        ):
            await self.manager.initialize()
            self.assertEqual(self.manager.state, "running")
            self.assertEqual(self.manager.status()["url"], f"http://{self.address.ip}:4096")
            launch.assert_not_awaited()

    async def test_failed_auth_probe_prevents_lan_bind(self):
        with (
            patch.object(server, "list_addresses", AsyncMock(return_value=[self.address])),
            patch.object(server, "find_binary", return_value=Path("/example/bin/opencode")),
            patch.object(server, "read_version", AsyncMock(return_value="2.6.7")),
            patch.object(server, "free_port", return_value=4096),
            patch.object(server, "verify_loopback", AsyncMock(side_effect=system.UserError("fixture"))),
            patch.object(server, "launch", AsyncMock()) as launch,
        ):
            with self.assertRaises(system.UserError):
                await self.manager.start(*self.address)
            self.assertIsNone(self.manager.status()["url"])
            self.assertFalse(self.manager.record_path.exists())
            launch.assert_not_awaited()

    async def test_reused_pid_is_not_signaled(self):
        with (
            patch.object(system.os, "pidfd_open", return_value=9),
            patch.object(system, "process_identity", return_value={**self.identity, "start": "456"}),
            patch.object(system.os, "close") as close,
            patch.object(system.signal, "pidfd_send_signal") as send,
        ):
            await system.stop_process(44, self.identity)
            send.assert_not_called()
            close.assert_called_once_with(9)
