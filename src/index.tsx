import { definePlugin, useQuickAccessVisible } from "@decky/api";
import {
  ButtonItem, DropdownItem, PanelSection, PanelSectionRow, TextField, ToggleField,
} from "@decky/ui";
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useRef, useState } from "react";

import {
  getPairingLink, getSettings, getStatus, result, revealPassword, startServer, stopServer, updateSettings,
} from "./api";
import type { Pairing, Settings, State, Status } from "./api";
import { addressKey, selectedAddress, visiblePairing } from "./panel-state.mjs";

const STATE_TEXT: Record<State, string> = {
  unknown: "Sin confirmar",
  not_installed: "OpenCode no encontrado",
  unsupported: "Versión no compatible",
  stopped: "Apagado",
  starting: "Iniciando",
  running: "En ejecución",
  stopping: "Deteniendo",
  error: "Error",
};

function message(error: unknown) {
  return error instanceof Error ? error.message : "No se pudo completar la operación.";
}

function SettingsPanel({ settings, save }: {
  settings: Settings;
  save: (binary: string, port: number) => Promise<void>;
}) {
  const [binary, setBinary] = useState(settings.binary);
  const [port, setPort] = useState(String(settings.port));
  const [saving, setSaving] = useState(false);
  const validPort = /^\d{4,5}$/.test(port) && Number(port) >= 1024 && Number(port) <= 65535;
  const validPath = binary.length <= 4096 && (binary === "" || binary.startsWith("/"));
  return (
    <PanelSection title="Configuración">
      <PanelSectionRow>
        <TextField label="Ruta a OpenCode" description="Vacía para autodetectar"
          value={binary} disabled={saving} onChange={(event) => setBinary(event.target.value)} />
      </PanelSectionRow>
      <PanelSectionRow>
        <TextField label="Puerto" description="Entre 1024 y 65535" mustBeNumeric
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
        }}>Guardar y detectar OpenCode</ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}

function Panel() {
  const [status, setStatus] = useState<Status | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [manual, setManual] = useState<string | null>(null);
  const [password, setPassword] = useState<{ value: string; instance: string } | null>(null);
  const [now, setNow] = useState(Date.now);
  const operation = useRef(0);
  const live = useRef(false);
  const working = useRef(false);
  const address = selectedAddress(status?.addresses ?? [], choice);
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
          }
        }
      } catch {
        if (!disposed && generation === operation.current) {
          setStatus(null);
          setError("Se perdió la conexión con el backend de Decky.");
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

  async function perform(action: () => Promise<void>) {
    if (working.current) return;
    working.current = true;
    operation.current += 1;
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      if (live.current) setError(message(failure));
    } finally {
      if (live.current) {
        try {
          const current = await getStatus();
          if (live.current) setStatus(current);
        } catch {
          if (live.current) setStatus(null);
        }
      }
      working.current = false;
      if (live.current) setBusy(false);
    }
  }

  return (
    <>
      <PanelSection title="Servidor local">
        <PanelSectionRow>
          <div role="status" aria-busy={busy}>{status ? STATE_TEXT[status.state] : "Consultando el servidor…"}
            {status?.version && ` · OpenCode ${status.version}`}</div>
        </PanelSectionRow>
        {status?.message && <PanelSectionRow><div>{status.message}</div></PanelSectionRow>}
        {!status?.managed && (
          <PanelSectionRow>
            <DropdownItem layout="below" label="Dirección de escucha" strDefaultLabel="Selecciona una red"
              disabled={busy || !status?.addresses.length}
              rgOptions={(status?.addresses ?? []).map((item) => ({
                data: addressKey(item), label: `${item.interface} · ${item.ip}`,
              }))}
              selectedOption={address && addressKey(address)}
              onChange={(item) => setChoice(String(item.data))} />
          </PanelSectionRow>
        )}
        {status && !status.managed && status.addresses.length === 0 && (
          <PanelSectionRow><div>No hay una IPv4 privada disponible. Comprueba el Wi-Fi o Ethernet.</div></PanelSectionRow>
        )}
        <PanelSectionRow>
          <ToggleField label="Servidor" description="Actívalo solo en una red privada de confianza."
            checked={status?.managed ?? false}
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
            })} />
        </PanelSectionRow>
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
              })}>{qr ? "Renovar QR" : "Generar QR"}</ButtonItem>
            </PanelSectionRow>
            {(qr || showManual) && (
              <PanelSectionRow>
                <div style={{ width: "100%", textAlign: "center" }}>
                  <QRCodeSVG value={qr?.url ?? url} title="Código QR de OpenCode Web"
                    size={208} marginSize={4} level="M"
                    style={{ display: "block", maxWidth: "100%", height: "auto", margin: "0 auto 8px" }} />
                  <div>{qr
                    ? `Un solo uso · caduca en ${Math.ceil((qr.expiresAt - now) / 1000)} s`
                    : "Abre OpenCode Web con inicio de sesión manual."}</div>
                </div>
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={busy} onClick={() => {
                setPairing(null);
                setPassword(null);
                setManual(showManual ? null : instance);
              }}>{showManual ? "Ocultar acceso manual" : "Acceso manual"}</ButtonItem>
            </PanelSectionRow>
            {showManual && (
              <>
                <PanelSectionRow><div>Usuario: <code>opencode</code></div></PanelSectionRow>
                <PanelSectionRow>
                  <ButtonItem layout="below" disabled={busy} onClick={() => void perform(async () => {
                    if (password?.instance === instance) {
                      setPassword(null);
                    } else {
                      const value = await result(revealPassword(instance));
                      if (live.current) setPassword({ value, instance });
                    }
                  })}>{password?.instance === instance ? "Ocultar contraseña" : "Revelar contraseña"}</ButtonItem>
                </PanelSectionRow>
                {password?.instance === instance && (
                  <PanelSectionRow><div style={{ overflowWrap: "anywhere" }}>{password.value}</div></PanelSectionRow>
                )}
              </>
            )}
          </>
        )}
        {error && <PanelSectionRow><div role="alert">{error}</div></PanelSectionRow>}
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || !status || status.managed || status.state === "unknown"}
            onClick={() => void perform(async () => {
              const next = settings ? null : await result(getSettings());
              if (live.current) setSettings(next);
            })}>{settings ? "Cerrar configuración" : "Configuración"}</ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      {settings && !status?.managed && <SettingsPanel settings={settings} save={(binary, port) => perform(async () => {
        await result(updateSettings(binary, port));
        if (live.current) setSettings(null);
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
