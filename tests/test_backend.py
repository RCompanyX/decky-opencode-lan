import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "py_modules"), str(ROOT)]

import main
from decky_opencode_lan import server, system


def setUpModule():
    logging.disable(logging.CRITICAL)
    unittest.addModuleCleanup(logging.disable, logging.NOTSET)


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

    def test_child_environment_drops_decky_library_path(self):
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": "/tmp/_MEI", "KEPT": "1"}, clear=True):
            self.assertEqual(system.child_environment(), {"KEPT": "1"})
            self.assertNotIn("LD_LIBRARY_PATH", system.user_environment()[1])
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": "/tmp/_MEI", "LD_LIBRARY_PATH_ORIG": "/lib"}, clear=True):
            self.assertEqual(system.child_environment(), {"LD_LIBRARY_PATH": "/lib"})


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

    async def test_startup_waits_while_opencode_is_not_ready(self):
        process = type("Process", (), {"pid": 44, "returncode": None})()
        info = b'{"pid":44}'
        responses = [ConnectionRefusedError(), (401, b""), (503, info), (401, b""), (200, info)]
        with patch.object(server, "request", side_effect=responses) as request:
            await server.wait_ready(process, self.address.ip, 4096, "fixture-secret")
            self.assertEqual(request.call_count, len(responses))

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

    def activate(self):
        self.manager.binary = Path("/example/bin/opencode")
        self.manager.version = "2.6.7"
        self.manager.state = "running"
        self.manager.active = {
            "pid": 44, "identity": self.identity, "interface": self.address.interface, "ip": self.address.ip,
            "port": 4096, "password": "fixture-secret",
        }

    async def test_damaged_files_are_set_aside(self):
        defaults = self.manager.settings
        for path in (self.manager.settings_path, self.manager.record_path):
            for content in ("{", "[]", "{}", '{"binary": "relative", "port": 1}'):
                with self.subTest(path=path.name, content=content):
                    self.manager.notices.clear()
                    path.write_text(content, encoding="utf-8")
                    with (
                        patch.object(server, "find_binary", return_value=Path("/example/bin/opencode")),
                        patch.object(server, "read_version", AsyncMock(return_value="2.6.7")),
                        patch.object(server, "list_addresses", AsyncMock(return_value=[self.address])),
                    ):
                        await self.manager.initialize()
                        self.assertFalse(path.exists())
                        self.assertEqual(system.invalid_path(path).read_text(encoding="utf-8"), content)
                        self.assertEqual(self.manager.settings, defaults)
                        self.assertEqual(self.manager.state, "stopped")
                        self.assertIn("damaged", self.manager.status()["message"])
                        await self.manager.update_settings("", 4097)
                        self.assertIsNone(self.manager.status()["message"])
                        self.manager.settings_path.unlink()
                        self.manager.settings = defaults

    async def check_failures(self, addresses, check, expected_stops):
        self.activate()
        with (
            patch.object(server, "list_addresses", AsyncMock(side_effect=addresses)),
            patch.object(server, "check_server", AsyncMock(side_effect=check)),
            patch.object(server, "process_identity", return_value=self.identity),
            patch.object(server, "stop_process", AsyncMock()) as stop,
        ):
            for expected in expected_stops:
                await self.manager.refresh()
                self.assertEqual(stop.await_count, expected)

    async def test_transient_failures_need_three_in_a_row(self):
        error = system.UserError("fixture")
        with self.subTest("network"):
            await self.check_failures(
                [error, error, [self.address], error, error, error], [True], [0, 0, 0, 0, 0, 1],
            )
        with self.subTest("API"):
            await self.check_failures(
                [[self.address]] * 6, [error, error, True, error, error, error], [0, 0, 0, 0, 0, 1],
            )

    async def test_slow_checks_keep_the_link_until_three_in_a_row(self):
        self.activate()
        with (
            patch.object(server, "list_addresses", AsyncMock(return_value=[self.address])),
            patch.object(server, "check_server", AsyncMock(side_effect=[False, False, True, False, False, False, True])),
            patch.object(server, "process_identity", return_value=self.identity),
        ):
            for state in ["running"] * 5 + ["error", "running"]:
                await self.manager.refresh()
                self.assertEqual(self.manager.state, state)
                self.assertEqual(self.manager.status()["url"] is not None, state == "running")

    async def test_network_grace(self):
        other = system.Address(self.address.interface, "192.168.9.9")
        cases = {
            # name: (enabled, [(seconds, addresses, expected state)])
            "off": (False, [(0, [], "stopped")]),
            "returns": (True, [(0, [], "waiting"), (19, [], "waiting"), (21, [self.address], "running"),
                               (30, [], "waiting"), (49, [], "waiting"), (50, [], "stopped")]),
            "other network": (True, [(0, [], "waiting"), (2, [other], "stopped")]),
        }
        for name, (enabled, steps) in cases.items():
            with self.subTest(name):
                self.activate()
                self.manager.settings["network_grace"] = enabled
                for seconds, addresses, state in steps:
                    with (
                        patch.object(server, "list_addresses", AsyncMock(return_value=addresses)),
                        patch.object(server, "check_server", AsyncMock(return_value=True)),
                        patch.object(server, "process_identity", return_value=self.identity),
                        patch.object(server.time, "monotonic", return_value=100 + seconds),
                        patch.object(server, "stop_process", AsyncMock()) as stop,
                    ):
                        await self.manager.refresh()
                    self.assertEqual(self.manager.state, state)
                    self.assertEqual(stop.await_count, int(state == "stopped"))
                    self.assertEqual(self.manager.status()["url"] is not None, state == "running")

    async def test_detection_can_be_retried(self):
        steps = [(None, None, "not_installed"), ("/x/opencode", None, "unverified"),
                 ("/x/opencode", "1.2.3", "unsupported"), ("/x/opencode", "2.6.7", "stopped")]
        for binary, version, state in steps:
            with (
                patch.object(server, "find_binary", return_value=binary and Path(binary)),
                patch.object(server, "read_version", AsyncMock(return_value=version)),
            ):
                await self.manager.detect()
            self.assertEqual(self.manager.state, state)

    async def test_selected_address_and_options_persist(self):
        self.manager.addresses = [self.address]
        with self.assertRaises(system.UserError):
            await self.manager.select_address("wifi-test", "192.168.4.3")
        await self.manager.select_address(*self.address)
        with patch.object(server, "find_binary", return_value=None):
            with self.assertRaises(system.UserError):
                await self.manager.set_network_grace("yes")
            await self.manager.set_network_grace(True)
            await self.manager.update_settings("", 4097)
        expected = {"binary": "", "port": 4097, "network_grace": True, "address": self.address._asdict()}
        restored = server.Server(
            home=self.manager.home, env={}, settings=self.manager.settings_path.parent, runtime=self.manager.runtime,
        )
        restored.load_settings()
        self.assertEqual(restored.settings, expected)
        # Files from 1.0.x have no optional keys, and a bad address is not worth a reset.
        for extra in ({}, {"address": {"interface": 1, "ip": "8.8.8.8"}}):
            system.write_json(restored.settings_path, {"binary": "", "port": 4097, **extra})
            restored.load_settings()
            self.assertEqual(restored.settings, {**expected, "network_grace": False, "address": None})
            self.assertEqual(restored.notices, [])

    async def test_unprotected_server_stops_immediately(self):
        with patch.object(server, "request", return_value=(200, b"{}")):
            with self.assertRaises(server.UnprotectedServer) as raised:
                await server.check_server(self.address.ip, 4096, 44, "fixture-secret")
        with patch.object(server, "request", return_value=(503, b"")):
            with self.assertRaises(system.UserError) as transient:
                await server.check_server(self.address.ip, 4096, 44, "fixture-secret")
        self.assertNotIsInstance(transient.exception, server.UnprotectedServer)
        await self.check_failures([[self.address]], [raised.exception], [1])

    async def test_cancelled_termination_kills_the_process(self):
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-c",
            "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(flush=True); time.sleep(60)",
            stdout=asyncio.subprocess.PIPE,
        )
        await process.stdout.readline()
        task = asyncio.create_task(server.terminate_child(process))
        await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(await asyncio.wait_for(process.wait(), timeout=2), -9)

    def finish_without_suspending(self, coroutine):
        # Decky may never resume the backend once it starts unloading.
        with self.assertRaises(StopIteration):
            coroutine.send(None)

    def plugin(self):
        plugin = main.Plugin()
        plugin.closing = False
        plugin.operations = set()
        plugin.server = self.manager
        return plugin

    async def test_unload_during_startup_leaves_no_processes(self):
        # The loopback probe comes first and has no record; the LAN launch does.
        for phase in ("probe", "launch"):
            with self.subTest(phase=phase):
                binary = self.manager.home / "opencode"
                pid_file = self.manager.home / f"{phase}.pid"
                binary.write_text(f"#!/bin/sh\necho $$ > '{pid_file}'\nexec sleep 60\n", encoding="utf-8")
                binary.chmod(0o700)
                plugin = self.plugin()
                probe = server.verify_loopback if phase == "probe" else AsyncMock()
                with (
                    patch.object(server, "find_binary", return_value=binary),
                    patch.object(server, "read_version", AsyncMock(return_value="2.6.7")),
                    patch.object(server, "list_addresses", AsyncMock(return_value=[self.address])),
                    patch.object(server, "free_port", return_value=4096),
                    patch.object(server, "check_server", AsyncMock(return_value=False)),
                    patch.object(server, "verify_loopback", probe),
                ):
                    start = asyncio.create_task(plugin.start_server(*self.address))
                    async with asyncio.timeout(5):
                        while not pid_file.exists() or not pid_file.read_text().strip():
                            await asyncio.sleep(0.01)
                        self.finish_without_suspending(plugin._unload())
                        self.assertIsNone(system.process_identity(int(pid_file.read_text())))
                        self.assertFalse(self.manager.record_path.exists())
                        self.assertEqual(list(self.manager.runtime.iterdir()), [])
                        self.assertFalse((await start)["ok"])

    async def test_uninstall_stops_recovered_server_and_keeps_settings(self):
        # A recovered server is not a child of this backend.
        output = await asyncio.create_subprocess_exec(
            "/bin/sh", "-c", "sleep 60 >/dev/null 2>&1 & echo $!", stdout=asyncio.subprocess.PIPE,
        )
        pid = int((await output.communicate())[0])
        self.assertNotIn(pid, system.child_pids())
        self.manager.active = {"pid": pid, "identity": system.process_identity(pid)}
        for path in (self.manager.settings_path, self.manager.record_path):
            path.write_text("{}", encoding="utf-8")
            system.invalid_path(path).write_text("{", encoding="utf-8")
        self.finish_without_suspending(self.plugin()._uninstall())
        self.assertIsNone(system.process_identity(pid))
        self.assertEqual(list(self.manager.settings_path.parent.iterdir()), [self.manager.settings_path])
        self.assertEqual(list(self.manager.runtime.iterdir()), [])

    def test_blocking_stop_kills_stubborn_and_skips_reused_pids(self):
        script = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(flush=True); time.sleep(60)"
        with subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE) as process:
            process.stdout.readline()
            identity = system.process_identity(process.pid)
            self.assertTrue(system.stop_processes_blocking({process.pid: {**identity, "start": "0"}}))
            self.assertIsNone(process.poll())
            self.assertTrue(system.stop_processes_blocking({process.pid: identity}))
            self.assertEqual(process.wait(timeout=1), -9)
