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

function chooser(layouts, { active = "capacity", overlay = "dialog" } = {}) {
  const actions = [];
  const herdr = {
    layouts,
    props: () => ({ overlay }),
    shared: () => active,
    theme: () => ({ selection: "selected" }),
    closeOverlay: id => actions.push(["close", id]),
    run: (...args) => actions.push(args),
  };
  const load = new Function("View", "div", "v_flex", "h_flex", "herdr",
    source.replace(/^import .*;$/gm, "").replace("export default class", "return class"));
  const Layouts = load(class {}, element, element, element, herdr);
  return { view: new Layouts(), actions };
}

const managed = [
  "capacity", "metro", "mission-control", "resource-economy", "herdr-powertools",
  "knowledge", "operations-lab", "herdr-t3", "board",
];
const optional = ["android-devices", "synology-nas", "supervision", "git-history-lab", "timeline-lab"];
const entries = view => view.render().children[1].children;
const ids = view => entries(view).map(entry => entry.attributes.get("id"));
const click = (node, context) => node.attributes.get("on_click")(null, context);

test("All starts with Capacity and only exposes known installed optional layouts", () => {
  for (const layouts of [undefined, () => [], () => null, () => "android-devices", () => {
    throw Error("unavailable");
  }]) {
    assert.deepEqual(ids(chooser(layouts).view), managed);
  }
  for (const id of optional) {
    const { view } = chooser(() => [id, "unknown-layout"]);
    assert.equal(ids(view)[0], "capacity");
    assert.deepEqual(ids(view).filter(name => !managed.includes(name)), [id]);
  }
});

test("filters group layouts and preserve native switch and active indicator", () => {
  const { view, actions } = chooser(() => optional);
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
