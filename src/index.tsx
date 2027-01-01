import { definePlugin, useQuickAccessVisible } from "@decky/api";
import {
  ButtonItem, DropdownItem, Navigation, PanelSection, PanelSectionRow, TextField, ToggleField,
} from "@decky/ui";
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useRef, useState } from "react";

import {
  detectOpencode, getPairingLink, getSettings, getStatus, result, revealPassword, selectAddress,
  setNetworkGrace, startServer, stopServer, updateSettings,
} from "./api";
import type { Pairing, Settings, State, Status } from "./api";
import { addressKey, selectedAddress, visiblePairing } from "./panel-state.mjs";

const STATE_TEXT: Record<State, string> = {
  unknown: "Unknown",
  not_installed: "OpenCode not found",
  unverified: "Could not check OpenCode",
  unsupported: "Unsupported version",
  stopped: "Stopped",
  starting: "Starting",
  running: "Running",
  waiting: "Waiting for the network",
  stopping: "Stopping",
  error: "Error",
};

function message(error: unknown) {
  return error instanceof Error ? error.message : "Could not complete the operation.";
}

function GitHubButton() {
  return (
    <PanelSectionRow>
      <ButtonItem layout="below" bottomSeparator="none" onClick={() => {
        Navigation.NavigateToExternalWeb("https://github.com/RCompanyX/decky-opencode-lan");
        Navigation.CloseSideMenus();
      }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: "8px" }}>
          <svg aria-hidden="true" width="1em" height="1em" viewBox="0 0 16 16"
            fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M7 3H3v10h10V9M10 2h4v4M14 2 7 9" />
          </svg>
          View on GitHub
        </span>
      </ButtonItem>
    </PanelSectionRow>
  );
}

function SettingsPanel({ settings, save, saveNetworkGrace }: {
  settings: Settings;
  save: (binary: string, port: number) => Promise<void>;
  saveNetworkGrace: (enabled: boolean) => void;
}) {
  const [binary, setBinary] = useState(settings.binary);
  const [port, setPort] = useState(String(settings.port));
  const [saving, setSaving] = useState(false);
  const validPort = /^\d{4,5}$/.test(port) && Number(port) >= 1024 && Number(port) <= 65535;
  const validPath = binary.length <= 4096 && (binary === "" || binary.startsWith("/"));
  return (
    <PanelSection title="Settings">
      <PanelSectionRow>
        <TextField label="OpenCode path" description="Leave blank to auto-detect"
          value={binary} disabled={saving} onChange={(event) => setBinary(event.target.value)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <TextField label="Port" description="Between 1024 and 65535" mustBeNumeric
          value={port} disabled={saving} onChange={(event) => setPort(event.target.value)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem layout="below" disabled={saving || !validPort || !validPath} onClick={async () => {
          setSaving(true);
          try {
            await save(binary, Number(port));
          } finally {
            setSaving(false);
          }
        }}>Save and find OpenCode</ButtonItem>
      </PanelSectionRow>
      <PanelSectionRow>
        <ToggleField label="Wait for the network"
          description="Keep OpenCode running for up to 20 s if its address disappears. Another network could reuse that address."
          checked={settings.network_grace} disabled={saving} onChange={saveNetworkGrace} />
      </PanelSectionRow>
      <GitHubButton />
    </PanelSection>
  );
}

function Panel() {
  const [status, setStatus] = useState<Status | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<"starting" | "stopping" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [manual, setManual] = useState<string | null>(null);
  const [password, setPassword] = useState<{ value: string; instance: string } | null>(null);
  const [now, setNow] = useState(Date.now);
  const operation = useRef(0);
  const live = useRef(false);
  const working = useRef(false);
  const address = selectedAddress(status?.addresses ?? [], choice, status?.selected);
  const instance = status?.instance;
  const url = status?.url;
  const qr = visiblePairing(pairing, status, now);
  const showManual = Boolean(url && instance && manual === instance);

  useEffect(() => {
    live.current = true;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const generation = operation.current;
      try {
        if (!working.current) {
          const current = await getStatus();
          if (!disposed && !working.current && generation === operation.current) {
            setStatus(current);
            setOffline(false);
          }
        }
      } catch {
        if (!disposed && generation === operation.current) {
          setStatus(null);
          setOffline(true);
        }
      } finally {
        if (!disposed) timer = setTimeout(poll, 2000);
      }
    }
    void poll();
    return () => {
      live.current = false;
      disposed = true;
      clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    if (!pairing) return;
    const timer = setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= pairing.expiresAt) setPairing(null);
    }, 500);
    return () => clearInterval(timer);
  }, [pairing]);

  useEffect(() => {
    setPairing(null);
    setManual(null);
    setPassword(null);
  }, [instance, url]);

  async function perform(action: () => Promise<void>, progress: typeof pending = null) {
    if (working.current) return;
    working.current = true;
    operation.current += 1;
    setBusy(true);
    setPending(progress);
    setError(null);
    try {
      await action();
    } catch (failure) {
      if (live.current) setError(message(failure));
    } finally {
      if (live.current) {
        try {
          const current = await getStatus();
          if (live.current) {
            setStatus(current);
            setOffline(false);
          }
        } catch {
          if (live.current) {
            setStatus(null);
            setOffline(true);
          }
        }
      }
      working.current = false;
      if (live.current) {
        setBusy(false);
        setPending(null);
      }
    }
  }

  return (
    <>
      <PanelSection title="Local server">
        <PanelSectionRow>
          <div role="status" aria-busy={busy}>{status ? STATE_TEXT[pending ?? status.state] : "Checking the server…"}
            {status?.version && ` · OpenCode ${status.version}`}</div>
        </PanelSectionRow>
        {!pending && status?.message && <PanelSectionRow><div>{status.message}</div></PanelSectionRow>}
        {!status?.managed && (
          <PanelSectionRow>
            <DropdownItem layout="below" label="Listen address" strDefaultLabel="Select a network"
              disabled={busy || !status?.addresses.length}
              rgOptions={(status?.addresses ?? []).map((item) => ({
                data: addressKey(item), label: `${item.interface} · ${item.ip}`,
              }))}
              selectedOption={address && addressKey(address)}
              onChange={(item) => {
                const key = String(item.data);
                const next = selectedAddress(status?.addresses ?? [], key);
                setChoice(key);
                if (next) {
                  result(selectAddress(next.interface, next.ip)).catch((failure) => {
                    if (live.current) setError(message(failure));
                  });
                }
              }} />
          </PanelSectionRow>
        )}
        {status && !status.managed && status.addresses.length === 0 && (
          <PanelSectionRow><div>No private IPv4 address is available. Check Wi-Fi or Ethernet.</div></PanelSectionRow>
        )}
        <PanelSectionRow>
          <ToggleField label="Server" description="Enable only on a trusted private network."
            checked={pending ? pending === "starting" : status?.managed ?? false}
            disabled={busy || !status || status.state === "starting" || status.state === "stopping"
              || (!status.managed && (!address || !["stopped", "error"].includes(status.state)))}
            onChange={(checked) => void perform(async () => {
              if (!checked) {
                setPairing(null);
                setManual(null);
                setPassword(null);
                await result(stopServer());
              } else if (address) {
                await result(startServer(address.interface, address.ip));
              }
            }, checked ? "starting" : "stopping")} />
        </PanelSectionRow>
        {status && ["not_installed", "unverified", "unsupported"].includes(status.state) && (
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy}
              onClick={() => void perform(async () => {
                await result(detectOpencode());
              })}>{busy ? "Looking for OpenCode…" : "Find OpenCode again"}</ButtonItem>
          </PanelSectionRow>
        )}
        {url && instance && (
          <>
            <PanelSectionRow><div>{url}</div></PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={busy} onClick={() => void perform(async () => {
                setPairing(null);
                setManual(null);
                setPassword(null);
                const link = await result(getPairingLink(instance));
                if (live.current) {
                  setNow(Date.now());
                  setPairing(link);
                }
              })}>{qr ? "Generate a new QR code" : "Generate QR code"}</ButtonItem>
            </PanelSectionRow>
            {(qr || showManual) && (
              <PanelSectionRow>
                <div style={{ width: "100%", textAlign: "center" }}>
                  <QRCodeSVG value={qr?.url ?? url} title="OpenCode Web QR code"
                    size={208} marginSize={4} level="M"
                    style={{ display: "block", maxWidth: "100%", height: "auto", margin: "0 auto 8px" }} />
                  <div>{qr
                    ? `Single use · expires in ${Math.ceil((qr.expiresAt - now) / 1000)} s`
                    : "Open OpenCode Web and sign in manually."}</div>
                </div>
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={busy} onClick={() => {
                setPairing(null);
                setPassword(null);
                setManual(showManual ? null : instance);
              }}>{showManual ? "Hide manual sign-in" : "Manual sign-in"}</ButtonItem>
            </PanelSectionRow>
            {showManual && (
              <>
                <PanelSectionRow><div>Username: <code>opencode</code></div></PanelSectionRow>
                <PanelSectionRow>
                  <ButtonItem layout="below" disabled={busy} onClick={() => void perform(async () => {
                    if (password?.instance === instance) {
                      setPassword(null);
                    } else {
                      const value = await result(revealPassword(instance));
                      if (live.current) setPassword({ value, instance });
                    }
                  })}>{password?.instance === instance ? "Hide password" : "Show password"}</ButtonItem>
                </PanelSectionRow>
                {password?.instance === instance && (
                  <PanelSectionRow><div style={{ overflowWrap: "anywhere" }}>{password.value}</div></PanelSectionRow>
                )}
              </>
            )}
          </>
        )}
        {offline && (
          <PanelSectionRow><div role="alert">Lost connection to the Decky backend.</div></PanelSectionRow>
        )}
        {error && <PanelSectionRow><div role="alert">{error}</div></PanelSectionRow>}
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || !status || status.managed || status.state === "unknown"}
            onClick={() => void perform(async () => {
              const next = settings ? null : await result(getSettings());
              if (live.current) setSettings(next);
            })}>{settings ? "Close settings" : "Settings"}</ButtonItem>
        </PanelSectionRow>
        {(!settings || status?.managed) && <GitHubButton />}
      </PanelSection>
      {settings && !status?.managed && <SettingsPanel settings={settings} save={(binary, port) => perform(async () => {
        await result(updateSettings(binary, port));
        if (live.current) setSettings(null);
      })} saveNetworkGrace={(enabled) => void perform(async () => {
        const saved = await result(setNetworkGrace(enabled));
        if (live.current) setSettings(saved);
      })} />}
    </>
  );
}

function Content() {
  const visible = useQuickAccessVisible();
  return visible ? <Panel /> : null;
}

export default definePlugin(() => ({
  name: "Decky OpenCode LAN",
  titleView: <>OpenCode LAN</>,
  content: <Content />,
  icon: <span aria-hidden="true">⌁</span>,
}));
