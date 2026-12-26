/** @param {{interface: string, ip: string}} address */
export function addressKey(address) {
  return `${address.interface}:${address.ip}`;
}

/**
 * @param {{interface: string, ip: string}[]} addresses
 * @param {string | null} selection
 */
export function selectedAddress(addresses, selection) {
  if (selection !== null) {
    return addresses.find((address) => addressKey(address) === selection);
  }
  return addresses.length === 1 ? addresses[0] : undefined;
}

/**
 * @param {{url: string, instance: string, expiresAt: number} | null} pairing
 * @param {{url: string | null, instance: string | null} | null} status
 * @param {number} now
 */
export function visiblePairing(pairing, status, now) {
  if (!pairing || !status?.url || pairing.instance !== status.instance || pairing.expiresAt <= now) {
    return null;
  }
  const prefix = `${status.url}/auth/connect/`;
  if (
    !pairing.url.startsWith(prefix)
    || !/^[A-Za-z0-9_-]{16,128}$/.test(pairing.url.slice(prefix.length))
  ) {
    return null;
  }
  return pairing;
}
