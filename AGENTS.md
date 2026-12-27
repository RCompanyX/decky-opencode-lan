# Decky OpenCode LAN

Decky Loader plugin: a Python backend that manages an `opencode serve` process, and a React panel for the Steam Deck QAM.

## Commands

Use Node 22 and the pnpm version pinned in `package.json`.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run typecheck
pnpm test                # frontend + backend; no build needed
pnpm run package         # builds, then writes ZIP + sha256 to artifacts/
```

- Single backend test: `python3 -m unittest tests.test_backend.ServerTests.test_network_grace`
- Single frontend test: `node --test --test-name-pattern="<name>" tests/frontend.test.mjs`
- CI runs backend tests on Python 3.11 and 3.14 with stricter warnings: `python3 -W error::ResourceWarning -m unittest discover -s tests -p 'test_*.py'`. Leaked sockets, files or subprocesses matter even if `pnpm test` passes.
- `python3 tests/opencode_smoke.py /path/to/opencode` needs a real OpenCode V2 binary (loopback and temporary profile only). CI does not run it; use it after changing launch, authentication, pairing or shutdown code.
- There is no linter or formatter.

## Structure

- `main.py`: Decky entrypoint and RPC methods. `py_modules/decky_opencode_lan/server.py`: state machine and process lifecycle. `system.py`: network, `/proc`, pidfd and file helpers.
- `src/index.tsx`: panel. `src/api.ts`: typed RPC bindings.
- `src/panel-state.mjs` is plain JavaScript with JSDoc because Node tests import it directly. Put testable UI logic there, without TypeScript syntax or Decky imports.
- Adding an RPC takes a `Server` method, an `ACTIONS` entry and a `Plugin` method in `main.py`, and a `callable` in `src/api.ts` with the same name and argument order. New states also go in `State` (`api.ts`) and `STATE_TEXT` (`index.tsx`).

## Backend constraints

- Standard library only, compatible with Python 3.11.
- Never `await` anything that suspends in `_unload` or `_uninstall`: Decky 4.0.0 then starves the event loop until SIGKILL. Cleanup goes through the synchronous `Server.shutdown()` and must fit in Decky's 5-second limit.
- `_uninstall` must keep `settings.json`, since Decky also runs it on every update.
- Never let subprocesses inherit `os.environ` directly; use `child_environment()`, `user_environment()` or a minimal explicit environment. Decky's PyInstaller `LD_LIBRARY_PATH` must not leak into children.
- Except for a live asyncio child handled by `terminate_child`, signal processes only through a pidfd after checking `process_identity`, so a reused PID or the user's own OpenCode is never stopped.
- `UserError` messages are shown in the UI. Use fixed text, and never put passwords, pairing codes or OpenCode output in messages or logs.
- Keep the security behavior: bind only to RFC 1918 IPv4 addresses, verify authentication on loopback before binding to the LAN, stop immediately if the API allows unauthenticated access, and never switch networks automatically.
- `Server` methods that change state hold `self.lock`, which is not reentrant. Inside it, call `stop_locked()`, not `stop()`.

## Content

- Do not add mentions of copyrighted material (characters, games, songs, artwork, etc.) to code, UI text, tests, docs or release notes. Use neutral, invented examples.
- This does not cover the license notices in `LICENSE`, `THIRD_PARTY_NOTICES.md` and `licenses/`, which must stay, or the names of products the plugin works with (OpenCode, Decky Loader, Steam Deck).

## Packaging and releases

- `scripts/package.py` uses an explicit file allowlist. Add new runtime or build files there if the existing globs miss them (`src/` globs are not recursive).
- Packaging fails if `@decky/api` is not 1.1.3 or the bundle includes a new npm dependency. Review licenses and update `THIRD_PARTY_NOTICES.md` before changing those checks.
- To release, bump `version` in `package.json` (`plugin.json` has none), merge to `main`, then push a matching `v<version>` tag. The workflow creates a draft release.
- Workflow actions are pinned to commit SHAs with a version comment; keep that format.
