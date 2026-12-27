import { deepEqual, equal } from "node:assert/strict";
import { test } from "node:test";
import { selectedAddress, visiblePairing } from "../src/panel-state.mjs";

const lan = { interface: "wifi-test", ip: "192.168.10.2" };
const ethernet = { interface: "eth-test", ip: "10.0.0.2" };

test("does not switch networks automatically after an address is selected", () => {
  deepEqual(selectedAddress([lan], null), lan);
  equal(selectedAddress([lan, ethernet], null), undefined);
  deepEqual(selectedAddress([lan, ethernet], "eth-test:10.0.0.2"), ethernet);
  equal(selectedAddress([lan], "eth-test:10.0.0.2"), undefined);
});

test("remembers an address only while the interface keeps it", () => {
  deepEqual(selectedAddress([lan, ethernet], null, ethernet), ethernet);
  deepEqual(selectedAddress([lan, ethernet], "wifi-test:192.168.10.2", ethernet), lan);
  equal(selectedAddress([lan, ethernet], null, { ...ethernet, ip: "10.0.0.3" }), undefined);
  deepEqual(selectedAddress([lan], null, ethernet), lan);
});

test("hides the QR code when it expires or the server stops or changes", () => {
  const status = { url: "http://192.168.10.2:4096", instance: "1:123" };
  const pairing = { url: `${status.url}/auth/connect/fixture_example_code`, instance: "1:123", expiresAt: 2000 };
  equal(visiblePairing(pairing, status, 1999), pairing);
  equal(visiblePairing(pairing, status, 2000), null);
  equal(visiblePairing(pairing, { ...status, url: null }, 1999), null);
  equal(visiblePairing(pairing, { ...status, instance: "1:124" }, 1999), null);
  equal(visiblePairing(pairing, { ...status, url: "http://10.0.0.2:4096" }, 1999), null);
  equal(visiblePairing({ ...pairing, url: `${pairing.url}/` }, status, 1999), null);
});
