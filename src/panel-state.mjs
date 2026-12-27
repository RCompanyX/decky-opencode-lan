/** @param {{interface: string, ip: string}} address */
export function addressKey(address) {
  return `${address.interface}:${address.ip}`;
}

/**
 * @param {{interface: string, ip: string}[]} addresses
 * @param {string | null} selection address chosen while the panel is open
 * @param {{interface: string, ip: string} | null} [saved] address remembered from an earlier visit
 */
export function selectedAddress(addresses, selection, saved = null) {
  if (selection !== null) {
    return addresses.find((address) => addressKey(address) === selection);
  }
  const remembered = saved && addresses.find((address) => addressKey(address) === addressKey(saved));
  if (remembered) return remembered;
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
