import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = (await readFile(new URL(
  "../../config/windows/herdr-app/android/mods/wsk-android-devices/main.js", import.meta.url,
), "utf8")).replace("@ANDROID_SCRIPT@", JSON.stringify("C:\\Fixture\\Android.ps1"));

function element() {
  return new Proxy({}, { get: (_, name, self) => (name === "when" ? (c, f) => (c ? f(self) : self) : () => self) });
}

// Run the mod against a scripted exec. Spawned work is awaited by the test.
function android(responses) {
  const calls = [];
  const exec = async (command, args) => {
    const action = args[args.indexOf("-Action") + 1];
    const target = args.includes("-Target") ? args[args.indexOf("-Target") + 1] : null;
    calls.push([action, target]);
    const next = responses.shift();
    if (next instanceof Error) throw next;
    return next;
  };
  const herdr = { checking: () => true, exec, props: () => ({}), spaces: () => [], theme: () => ({}) };
  const load = new Function("View", "div", "h_flex", "v_flex", "checking", "exec", "props", "spaces", "theme",
    source.replace(/^import .*;$/gm, "").replace("export default class", "return class"));
  const Android = load(class {}, element, element, element, herdr.checking, herdr.exec, herdr.props,
    herdr.spaces, herdr.theme);
  const view = new Android();
  const tasks = [];
  const cx = { notify() {}, spawn: body => tasks.push(body(cx)) };
  view.init({ labels: {} }, cx);
  const settle = async () => { while (tasks.length) await tasks.shift(); };
  return { view, cx, calls, settle };
}

const ok = value => ({ code: 0, stdout: value, stderr: "" });
const target = n => n + ":" + "a".repeat(64);

test("parses a BOM-prefixed Devices response and reads health through fallback", async () => {
  const devices = { State: "CONNECTED", RefreshedAt: "2026-01-01T00:00:00Z", Devices: [
    { State: "CONNECTED", Model: "SM_X910", Connection: "USB + Wi-Fi", Target: target(11), Fallback: target(12) },
  ] };
  const { view, cx, calls, settle } = android([
    ok("\uFEFF" + JSON.stringify(devices) + "\r\n"),
    ok(JSON.stringify({ State: "DISCONNECTED" })),
    ok(JSON.stringify({ State: "CONNECTED", Data: { BatteryPercent: 50 } })),
  ]);
  view.refresh(cx);
  await settle();
  assert.equal(view.status, "CONNECTED");
  assert.deepEqual(calls, [["Devices", null], ["Health", target(11)], ["Health", target(12)]]);
  assert.equal(view.devices[0].health.BatteryPercent, 50);
  view.render();
});

test("does not fall back without a validated fallback or on other states", async () => {
  const devices = { State: "CONNECTED", Devices: [{ State: "CONNECTED", Model: "M", Target: target(11) }] };
  const { view, cx, calls, settle } = android([
    ok(JSON.stringify(devices)), ok(JSON.stringify({ State: "DISCONNECTED" })),
  ]);
  view.refresh(cx);
  await settle();
  assert.deepEqual(calls.map(([action]) => action), ["Devices", "Health"]);
  assert.equal(view.devices[0].healthStatus, "DISCONNECTED");
});

test("makes helper failures visible without exposing rejection details", async () => {
  for (const [response, expected] of [
    [{ code: 1, stdout: "", stderr: "private" }, "Windows helper exit 1"],
    [ok("  \r\n"), "Windows helper returned no output"],
    [ok("not json"), "Windows helper returned invalid JSON"],
    [ok("[]"), "Windows helper returned an unexpected schema"],
    [new Error("spawn C:\\Users\\private\\x failed"), "exec rejected or timed out"],
  ]) {
    const { view, cx, settle } = android([response]);
    view.refresh(cx);
    await settle();
    assert.equal(view.status, "Windows diagnostic unavailable · " + expected);
    assert.doesNotMatch(view.status, /private/);
    view.render();
  }
});
