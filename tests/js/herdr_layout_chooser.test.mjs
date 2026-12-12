import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL(
  "../../config/windows/herdr-app/hec/mods/wsk-layouts/main.js", import.meta.url,
), "utf8");

// The native builder is fluent. Record its tree and handlers for deterministic assertions.
function element() {
  const shape = { children: [], attributes: new Map() };
  return new Proxy(shape, {
    get(target, name, self) {
      if (name in target) return target[name];
      return value => {
        if (name === "child") target.children.push(value);
        else target.attributes.set(name, value);
        return self;
      };
    },
  });
}

function chooser(layouts, { active = "capacity", overlay = "dialog", exec, checking = false } = {}) {
  const actions = [];
  const probes = [];
  const herdr = {
    layouts,
    checking: () => checking,
    exec: async (...args) => {
      probes.push(args);
      if (!exec) throw Error("fixture: no probe");
      return exec(...args);
    },
    props: () => ({ overlay }),
    shared: () => active,
    theme: () => ({ selection: "selected" }),
    closeOverlay: id => actions.push(["close", id]),
    run: (...args) => actions.push(args),
  };
  const load = new Function("View", "div", "v_flex", "h_flex", "herdr",
    source.replace(/^import .*;$/gm, "").replace("export default class", "return class")
      .replace("@WSL_APP_ROOT@", JSON.stringify("/fixture/app")).replace("@WSL_MACHINE@", JSON.stringify("fixture-wsl")));
  const Layouts = load(class {}, element, element, element, herdr);
  return { view: new Layouts(), actions, probes };
}

// Runs init with a context that exposes no timers: the probe may only be spawned once.
async function opened(view) {
  const pending = [];
  let notifications = 0;
  const cx = { spawn: work => pending.push(work(cx)), notify: () => notifications++ };
  view.init({}, cx);
  await Promise.all(pending);
  return { spawned: pending.length, notifications };
}

const reachable = (ports = { DSM: true, SMB: false }) => () => ({
  code: 0, stdout: JSON.stringify({ ports, checkedAt: "2000-01-01T00:00:00Z" }),
});

const managed = [
  "capacity", "metro", "mission-control", "resource-economy", "herdr-powertools",
  "knowledge", "operations-lab", "herdr-t3", "board",
];
const optional = ["android-devices", "synology-nas", "supervision", "git-history-lab", "timeline-lab"];
const entries = view => view.render().children[1].children;
const ids = view => entries(view).map(entry => entry.attributes.get("id"));
const click = (node, context) => node.attributes.get("on_click")(null, context);

test("All starts with Capacity and only exposes known installed optional layouts", async () => {
  for (const layouts of [undefined, () => [], () => null, () => "android-devices", () => {
    throw Error("unavailable");
  }]) {
    assert.deepEqual(ids(chooser(layouts).view), managed);
  }
  for (const id of optional) {
    const { view } = chooser(() => [id, "unknown-layout"], { exec: reachable() });
    await opened(view);
    assert.equal(ids(view)[0], "capacity");
    assert.deepEqual(ids(view).filter(name => !managed.includes(name)), [id]);
  }
});

test("filters group layouts and preserve native switch and active indicator", async () => {
  const { view, actions } = chooser(() => optional, { exec: reachable() });
  await opened(view);
  const tabs = view.render().children[0].children;
  assert.deepEqual(tabs.map(tab => tab.children[0]),
    ["All", "Engineering", "Knowledge", "Infrastructure", "Labs"]);
  assert.equal(tabs[0].attributes.get("bg"), "selected");
  assert.equal(entries(view)[0].children[0], "✓ Capacity");
  click(entries(view)[0]);
  assert.deepEqual(actions.splice(0), [["close", "dialog"]]);

  const groups = [
    managed.slice(0, 5), ["knowledge"], ["operations-lab", "android-devices", "synology-nas"],
    [...managed.slice(7), ...optional.slice(2)],
  ];
  let notifications = 0;
  for (const [index, group] of groups.entries()) {
    click(tabs[index + 1], { notify: () => notifications++ });
    assert.deepEqual(ids(view), group);
    assert.equal(view.render().children[0].children[index + 1].attributes.get("bg"), "selected");
  }
  assert.equal(notifications, groups.length);
  click(entries(view).at(-1));
  assert.deepEqual(actions, [["close", "dialog"], ["layout.switch", { name: "timeline-lab" }]]);
});

test("installed Android layout keeps its active label and opens the chooser", () => {
  const { view, actions } = chooser(() => ["android-devices"], {
    active: "android-devices", overlay: null,
  });
  const button = view.render();
  assert.deepEqual(button.children, ["Android Devices ▾"]);
  click(button);
  assert.deepEqual(actions, [["mod.open", { name: "wsk-layouts" }]]);
});

test("NAS entry requires the native layout and one bounded probe when the chooser opens", async () => {
  const { view, probes } = chooser(() => ["synology-nas"], { exec: reachable() });
  assert.equal(ids(view).includes("synology-nas"), false, "hidden before the probe answers");
  assert.deepEqual(await opened(view), { spawned: 1, notifications: 1 });
  assert.deepEqual(probes, [["python3", ["/fixture/app/mods/wsk-synology-nas/probe.py"],
    { on: "fixture-wsl", timeout: 4000 }]]);
  assert.ok(ids(view).includes("synology-nas"));
  view.render();
  view.render();
  assert.equal(probes.length, 1, "rendering does not probe again");
});

test("NAS entry fails closed on every probe failure", async () => {
  const failures = [
    undefined,
    () => ({ code: 1, stdout: "" }),
    () => ({ code: 0, stdout: "not json" }),
    () => ({ code: 0, stdout: "{}" }),
    () => ({ code: 0, stdout: JSON.stringify({ ports: null }) }),
    reachable({ DSM: false, SMB: false }),
    reachable({ DSM: "yes" }),
    () => { throw Error("fixture: timeout"); },
  ];
  for (const exec of failures) {
    const { view, probes } = chooser(() => ["synology-nas"], { exec });
    assert.deepEqual(await opened(view), { spawned: 1, notifications: 1 });
    assert.equal(probes.length, 1);
    assert.equal(ids(view).includes("synology-nas"), false);
  }
});

test("NAS probe never runs for the bar button, a missing layout or native checking", async () => {
  const cases = [
    chooser(() => ["synology-nas"], { overlay: null, exec: reachable() }),
    chooser(() => ["android-devices"], { exec: reachable() }),
    chooser(undefined, { exec: reachable() }),
    chooser(() => ["synology-nas"], { checking: true, exec: reachable() }),
  ];
  for (const { view, probes } of cases) {
    assert.deepEqual(await opened(view), { spawned: 0, notifications: 0 });
    assert.deepEqual(probes, []);
  }
  const unprobed = cases.at(-1).view;
  assert.equal(ids(unprobed).includes("synology-nas"), false, "never probed means hidden");
});
