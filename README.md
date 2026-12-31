# Decky OpenCode LAN

An unofficial Decky plugin for opening OpenCode Web from a Steam Deck on a
trusted local network. This project is not affiliated with Decky Loader,
Valve, or Anomaly.

From the Quick Access Menu (QAM), you can start a dedicated OpenCode server,
generate a QR code to open OpenCode Web on your phone, and stop the server
when you're done. Closing the QAM hides access credentials and leaves the
server running.

![Decky OpenCode LAN running in the Steam Deck Quick Access Menu](docs/decky-opencode-lan.png)

## Requirements

- A Steam Deck with Decky Loader supporting frontend API v2 and Python 3.11
  or later for the backend. The plugin runs as the SteamOS user.
- A native OpenCode V2 binary installed and configured for that account.
  The server uses the account's existing settings and data. The plugin
  does not copy credentials or manage subscriptions. If your launcher
  depends on an interactive `PATH` or starts a separate process, point the
  plugin at the native binary instead.
- A private IPv4 address over Wi-Fi or Ethernet and connectivity between
  the Deck and the phone. Client isolation on some networks blocks the connection.

## Installation and use

1. Download the ZIP and its `.sha256` file from
   [GitHub Releases](https://github.com/RCompanyX/decky-opencode-lan/releases),
   or build them using the steps below. Verify the archive with
   `sha256sum -c <file>.sha256`.
2. If your version of Decky offers installation from a URL, use a download
   URL accessible only from your trusted network. If it supports manual
   deployment, extract the ZIP and copy the entire `decky-opencode-lan`
   folder to Decky's plugin directory (usually `~/homebrew/plugins/`).
   Follow the [Decky Loader guide](https://github.com/SteamDeckHomebrew/decky-loader#-getting-started)
   for your version to manage permissions and reload Decky.
3. In Gaming Mode, open **… → Decky → Decky OpenCode LAN**. If OpenCode is
   not detected, select **Find OpenCode again** after installing it, or open
   **Settings** and enter its absolute path. The default
   port is 4096. You can change it while the server is stopped.
4. Check the displayed interface and IP address. If there are several, the
   plugin remembers your choice while that interface keeps the same address. Turn on **Server**, and
   select **Generate QR code**. Scan it with your phone's camera and open
   the link in your browser. If the link expires or has already been used,
   generate a new one. If your version does not support pairing, choose
   **Manual sign-in** and show the password when you need to enter it.
5. When you're done, turn off **Server**. You can uninstall the plugin from
   Decky settings. This does not remove OpenCode, its data, or its sessions.
   The plugin's own settings also remain, because Decky uninstalls the old
   version on every update. They contain no credentials. To remove them, delete
   `~/homebrew/settings/decky-opencode-lan/`.

## Scope and security

- The plugin uses `opencode serve`. It checks V2 authentication first on
  loopback and then on the LAN instance. It does not reconfigure the shared
  TUI service and stops only its own process. If the selected address goes
  away, it stops that process instead of switching networks automatically.
  It also stops if the API allows unauthenticated access, or after three
  consecutive failures to list the network or validate the API's response.
- **Wait for the network** in **Settings** is off by default. When it is on,
  the server keeps running for up to 20 seconds after its address disappears,
  which helps after suspend or a brief Wi-Fi drop. It stops immediately if that
  interface gets a different address, but the plugin cannot detect another
  network that assigns the same one.
- OpenCode can access files, run tools, and use the models configured in
  SteamOS. Use it only on a trusted private network: HTTP does not encrypt the
  session. The plugin does not offer remote access, tunnels, or automatic
  startup. It cannot determine whether a network is trustworthy.
- The QR code is generated locally. Its link expires and can be used only once;
  the browser session is separate. Hiding the QR code or generating a new one
  does not revoke a link that has already been issued. The dedicated server
  gets a new password on each start. The password is stored in a private
  recovery file only while the server is running. If that file is damaged, the
  plugin keeps it as `server.json.invalid` in its private data directory
  until you uninstall the plugin.
- OpenCode V1 is not supported. Manual web sign-in is available for V2
  versions without compatible pairing.

## Troubleshooting

The plugin logs state changes and errors to Decky's log directory for this
plugin (usually `~/homebrew/logs/decky-opencode-lan/`). It does not log
passwords, pairing codes, or OpenCode's output. If saved settings are damaged,
the plugin sets them aside as `settings.json.invalid`, restores the defaults,
and shows a notice.

## Build and test

Tested on Linux with Node.js 22.24.0, pnpm 9.15.9, and Python 3.14.10.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run typecheck
pnpm test
pnpm run package
```

`pnpm run package` writes the ZIP and its SHA-256 checksum to `artifacts/`.
The ZIP also contains the source and build files needed to reproduce the bundle.
To use a modified version of `@decky/api`, build its source under
`licenses/decky-api/` (the ZIP includes the original `tsconfig.json`), install
that local package in place of the npm dependency, and rebuild with
`pnpm run build`. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

GitHub Actions runs these checks on every pull request and push to `main`. To
prepare a release, update `version` in `package.json`, merge it into `main`, and
push a matching `v<version>` tag. The workflow checks the tag and creates a
draft release with the ZIP and checksum, ready for notes and publishing.

The optional protocol smoke test uses only loopback and a temporary profile.
It does not use the normal installation's sessions or credentials:

```sh
python3 tests/opencode_smoke.py /path/to/opencode
```

**Hardware testing:** QR pairing was confirmed on a Steam Deck running
SteamOS 3.9.10, Decky 4.0.0, and OpenCode 2.4.4. A brief Wi-Fi drop and
suspend and resume were confirmed with **Wait for the network** on. The plugin
has also been validated with OpenCode 2.7.0. Full controller navigation,
Android and iOS separately, configured providers, switching between networks,
and use alongside the TUI still need testing.

## References

- [Official Decky template, base revision](https://github.com/SteamDeckHomebrew/decky-plugin-template/tree/b75c4e98065dd05e8edf29b38c5b8766bdf1687d)
- [OpenCode Web](https://opencode.ai/docs/cli/web/) and the [OpenCode API](https://opencode.ai/docs/build/api/#tag-server)
- [OpenCode #54871: CLI QR code format](https://github.com/anomalyco/opencode/issues/54871)
  and [#53710: `pair --url` and server selection](https://github.com/anomalyco/opencode/issues/53710)

See [LICENSE](LICENSE) for both the project license and the original template license.
