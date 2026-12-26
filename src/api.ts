import { callable } from "@decky/api";

export type Address = { interface: string; ip: string };
export type State = "unknown" | "not_installed" | "unsupported" | "stopped" |
  "starting" | "running" | "stopping" | "error";
export type Status = {
  state: State;
  version: string | null;
  message: string | null;
  addresses: Address[];
  managed: boolean;
  url: string | null;
  instance: string | null;
};
export type Settings = { binary: string; port: number };
export type Pairing = { url: string; expiresAt: number; instance: string };
type Result<T> = { ok: true; value: T } | { ok: false; message: string };

export const getStatus = callable<[], Status>("get_status");
export const getSettings = callable<[], Result<Settings>>("get_settings");
export const updateSettings = callable<[string, number], Result<Settings>>("update_settings");
export const startServer = callable<[string, string], Result<null>>("start_server");
export const stopServer = callable<[], Result<null>>("stop_server");
export const getPairingLink = callable<[string], Result<Pairing>>("get_pairing_link");
export const revealPassword = callable<[string], Result<string>>("reveal_access_password");

export async function result<T>(operation: Promise<Result<T>>): Promise<T> {
  let response: Result<T>;
  try {
    response = await operation;
  } catch {
    throw new Error("No se pudo contactar con el backend de Decky.");
  }
  if (!response.ok) {
    throw new Error(response.message);
  }
  return response.value;
}
