// Run with the pinned Git Graph mod directory after applying the WSK patch.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import vm from "node:vm";

const mod = process.argv[2];
assert.ok(mod, "Supply the patched Git Graph mod directory");
const graph = await readFile(join(mod, "graph.js"), "utf8");
const action = await readFile(join(mod, "execute.js"), "utf8");
function section(first, next) {
  const start = graph.indexOf(first);
  const end = graph.indexOf(next, start);
  assert.ok(start >= 0 && end > start, first);
  return graph.slice(start, end);
}
const denial = await import("data:text/javascript," + encodeURIComponent(action.replace(/^import .*;$/m, "")));
assert.equal((await denial.executeAction({ type: "checkout" }, {}, {}, () => {
  assert.fail("read-only Graph invoked Git");
})).ok, false);

const ok = { code: 0, stdout: "", stderr: "" };
const readFolder = vm.runInNewContext(section("async function readFolder", "// A row's status:") + "\nreadFolder", {
  exec: async (program, args) => args.includes("--show-toplevel") ? { ...ok, stdout: "/repo-a" } : ok,
  READ: [], STATUS: [], logArgs: () => [], parseLog: () => [], parseStatus: () => [], scopeOf: () => "",
});
await assert.rejects(readFolder("/repo-a", "core", { limit: 1 }), /History returned no rows/);

let where = { cwd: "/repo-a", on: "core" };
let result = { root: "/repo-a", base: ["first commit"], signature: "one", scope: "", files: [] };
let failure;
let pending;
const reads = [];
const context = {
  PAGE: 300, SEEN: 24, UNCOMMITTED: "uncommitted",
  scopeOf: () => "",
  keep: (map, key, value) => map.set(key, value),
  sameFiles: () => true,
  location: () => where,
  props: () => ({ historyOnlyPaths: ["/vault"] }),
  readFolder: async (target, on, options) => {
    reads.push({ target, status: options.status });
    if (failure) throw failure;
    return result;
  },
};
const Graph = vm.runInNewContext(
  section("const folderState =", "// Everything the table") +
  "(class { " + section("  key() {", "  async scan(") + `
    build() { this.commits = this.base.slice(); this.state = "ready"; this.error = null; }
  })`, context,
);
const view = new Graph();
view.seen = new Map();
view.reset();
const timers = [];
const cx = { spawn: fn => { pending = fn(cx); }, notify() {}, timer: { after: (ms, fn) => timers.push({ ms, fn }) } };
async function refresh() {
  view.refresh(cx);
  await pending;
}

await refresh();
assert.equal(view.commits[0], "first commit");
failure = new Error("transport timeout");
await refresh();
assert.equal(view.state, "ready");
assert.equal(view.commits[0], "first commit");
assert.equal(view.error, "transport timeout");
assert.match(graph, /Stale history · Refresh failed/);

failure = null;
await refresh(); // Identical history must clear the stale marker.
assert.equal(view.error, null);

failure = Object.assign(new Error("details unavailable"), { root: "/new-root-at-same-folder" });
await refresh();
assert.equal(view.state, "error");
assert.equal(view.root, null);

failure = new Error("other repo unavailable");
where = { cwd: "/repo-b", on: "core" };
await refresh();
assert.equal(view.state, "error");
assert.equal(view.commits.length, 0);
assert.equal(view.error, "other repo unavailable");
assert.equal(reads[0].status, true);

failure = null;
where = { cwd: "/vault/nested", on: "core" };
result = { ...result, root: "/vault" };
await refresh();
assert.deepEqual(reads.at(-1), { target: "/vault/nested", status: false });
const beforeTimer = reads.length;
view.refresh(cx, true, true);
view.refresh(cx, false);
assert.equal(reads.length, beforeTimer);
await refresh();
assert.equal(reads.length, beforeTimer + 1);
assert.equal(reads.at(-1).status, false);

where = { cwd: "/vault-unrelated", on: "core" };
await refresh();
assert.equal(reads.at(-1).status, true);

// A cold read refused by Core's exec cap gets one delayed retry, never a poll.
const full = new Error("`herdr.exec`: 16 execs are running already");
const runRetry = async () => { timers.shift().fn(cx); await pending; };
timers.length = 0; failure = full; where = { cwd: "/repo-c", on: "core" };
result = { ...result, root: "/repo-c" };
await refresh();
assert.equal(view.state, "error");
assert.equal(timers.length, 1);
assert.ok(timers[0].ms >= 2000 && timers[0].ms <= 3000);
failure = null; await runRetry();
assert.equal(view.state, "ready");
assert.equal(view.error, null);
assert.equal(timers.length, 0);

failure = full; where = { cwd: "/repo-e", on: "core" };
await refresh(); assert.equal(timers.length, 1);
await runRetry(); // still full: shown as an error, no second retry
assert.equal(view.state, "error");
assert.equal(timers.length, 0);

failure = full; where = { cwd: "/repo-f", on: "core" };
await refresh(); assert.equal(timers.length, 1);
where = { cwd: "/repo-g", on: "core" }; failure = null;
let seen = reads.length; await runRetry(); // folder changed: obsolete
assert.equal(reads.length, seen);

failure = full; where = { cwd: "/repo-h", on: "core" };
await refresh(); assert.equal(timers.length, 1);
failure = null; await refresh(); // newer manual refresh supersedes the retry
seen = reads.length; await runRetry();
assert.equal(reads.length, seen);

failure = new Error("transport timeout"); where = { cwd: "/repo-i", on: "core" };
await refresh();
assert.equal(timers.length, 0);
failure = full; view.refresh(cx, true, true); await pending; // a timer poll never retries
assert.equal(timers.length, 0);

failure = full; where = { cwd: "/vault/nested", on: "core" };
await refresh(); assert.equal(timers.length, 1);
failure = null; seen = reads.length; await runRetry();
assert.equal(reads.length, seen + 1);
assert.deepEqual(reads.at(-1), { target: "/vault/nested", status: false });
assert.ok(reads.every((read) => read.target.startsWith("/vault/") ? read.status === false : true));
console.log("Pinned Graph regression checks passed.");

// Exercise the list method against the v0.1.21 builder contract. Its viewport
// must remain finite as the panel shrinks and as window pixels change scale.
const element = () => {
  const calls = new Map();
  return new Proxy({ calls }, {
    get(target, name, self) {
      if (name in target) return target[name];
      return (...args) => { calls.set(name, args); return self; };
    },
  });
};
let zoom = 1.25, list;
const renderList = vm.runInNewContext(
  "(class { " + section("  list(t, mono) {", "  detailsPane(") + "}).prototype.list",
  {
    div: element, laneColors: () => [], settings: () => ({ zoom }), PAGE: 300,
    v_virtual_list(id, count, extent, key, render) {
      const node = element();
      list = { id, count, extent, key, render, node };
      return node;
    },
    Scrollbar: { vertical: element },
  },
);
let notifications = 0;
const notify = { notify() { notifications++; } };
const listView = {
  listId: "fixture-rows", commits: [{ hash: "one" }, { hash: "two" }],
  rowH: () => 24, listRow: () => 24, graphWidth: () => 60,
  row: (index) => "row " + index,
};
let viewport = renderList.call(listView, {}, "");
assert.equal(list.node.calls.get("h")?.[0], 24, "first-frame list needs an explicit height");
const resize = viewport.calls.get("on_size_change")[0];
resize({ height: 300 }, notify);
resize({ height: 300 }, notify);
assert.equal(notifications, 1);
viewport = renderList.call(listView, {}, "");
assert.equal(list.node.calls.get("h")[0], 240);
assert.equal(list.count, 2);
assert.equal(list.key(1), "two");
assert.deepEqual(Array.from(list.render({ start: 0, end: 2 })), ["row 0", "row 1"]);

viewport.calls.get("on_size_change")[0]({ height: 125 }, notify);
renderList.call(listView, {}, "");
assert.equal(list.node.calls.get("h")[0], 100);
zoom = 1;
renderList.call(listView, {}, "");
assert.equal(list.node.calls.get("h")[0], 125);
console.log("Pinned Graph viewport, ranges, keys, resize and zoom checks passed.");
