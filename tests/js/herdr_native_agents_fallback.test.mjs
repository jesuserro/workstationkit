import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../../config/windows/herdr-app/agent-processes/fallback.js", import.meta.url), "utf8");
const { mergeProcessPresence, parseProcessPresence } = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);
const MACHINE = "fixture-wsl";

function dxk(agent, pid, cwd, extra = {}) {
  return {
    agent,
    pid,
    starttime_ticks: pid * 100,
    identity: `${pid}:${pid * 100}`,
    state: "RUNNING",
    cwd,
    repo_root: cwd,
    project: cwd?.split("/").filter(Boolean).at(-1) ?? null,
    ...extra,
  };
}

function terminal(id, program, pid, cwd, extra = {}) {
  return {
    address: `${MACHINE}/${id}`,
    state: "live",
    pid: 1000,
    cwd,
    program: { key: program },
    foreground: pid ? { pid, cwd } : null,
    ...extra,
  };
}

function native(id, program, app = program) {
  return { address: `${MACHINE}/${id}`, program: { key: program }, app };
}

function merge({ natives = [], terminals = [], processes = [] }) {
  return mergeProcessPresence(natives, terminals, processes, MACHINE);
}

test("parses the DXK schema without inventing activity", () => {
  const rows = parseProcessPresence({ schema_version: 1, agents: [
    dxk("claude", 42, "/work/external", { state: "UNKNOWN", repo_root: null, project: null }),
    dxk("unsupported", 43, "/work/no"),
    dxk("codex", -1, "/work/no"),
    { agent: "codex", pid: 44, identity: "44:1", state: "RUNNING" },
  ] });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].state, "UNKNOWN");
  assert.equal(rows[0].identity, "42:4200");
  assert.equal(rows[0].repo_root, null);
});

test("rejects malformed roots and conflicting process identities", () => {
  assert.throws(() => parseProcessPresence({ agents: [] }), /schema/);
  assert.throws(() => parseProcessPresence({ schema_version: 2, agents: [] }), /schema/);
  const rows = parseProcessPresence({ schema_version: 1, agents: [
    dxk("codex", 42, "/work/one"),
    dxk("codex", 42, "/work/two"),
    dxk("claude", 42, "/work/claude"),
  ] });
  assert.deepEqual(rows, []);
});

test("reported native terminal owns the row and suppresses its process duplicate", () => {
  const process = dxk("opencode", 506156, "/work/repo");
  const rows = merge({
    natives: [native("t1", "opencode")],
    terminals: [terminal("t1", "opencode", process.pid, process.cwd)],
    processes: [process],
  });
  assert.deepEqual(rows, []);
});

test("OSC app identity takes precedence over foreground program matching", () => {
  const process = dxk("cursor-agent", 699, "/work/cursor");
  const term = terminal("t0", "codex", process.pid, process.cwd);
  term.report = { app: "cursor-agent" };
  const reported = native("t0", "codex", "cursor-agent");
  const rows = merge({ natives: [reported], terminals: [term], processes: [process] });
  assert.deepEqual(rows, []);
});

test("unreported native terminal gets one exact process-presence row", () => {
  const process = dxk("cursor-agent", 700, "/work/cursor");
  const rows = merge({
    terminals: [terminal("t7", "cursor", process.pid, process.cwd)],
    processes: [process],
  });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].terminal, `${MACHINE}/t7`);
  assert.equal(rows[0].association, "pid+provider+cwd");
  assert.equal(rows[0].external, false);
  assert.equal(rows[0].status, null);
  assert.equal(rows[0].activity, "unknown");
  assert.equal(rows[0].presence, "RUNNING");
});

test("external process has no terminal association or native status", () => {
  const rows = merge({ processes: [dxk("claude", 701, "/work/external", { state: "UNKNOWN" })] });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].terminal, null);
  assert.equal(rows[0].association, null);
  assert.equal(rows[0].external, true);
  assert.equal(rows[0].status, null);
  assert.equal(rows[0].presence, "UNKNOWN");
});

test("same provider and cwd as a reported native row fails closed against duplication", () => {
  const process = dxk("claude", 702, "/work/native");
  const rows = merge({
    natives: [native("t2", "claude", "claude-code")],
    terminals: [terminal("t2", "claude", null, process.cwd)],
    processes: [process],
  });
  assert.deepEqual(rows, []);
});

test("unknown cwd suppresses only ambiguous same-provider native candidates", () => {
  const process = dxk("claude", 710, null, { repo_root: null, project: null });
  const suppressed = merge({
    natives: [native("t3", "claude")],
    terminals: [terminal("t3", "claude", null, "/work/native")],
    processes: [process],
  });
  assert.deepEqual(suppressed, []);
  const visible = merge({ processes: [process] });
  assert.equal(visible.length, 1);
  assert.equal(visible[0].external, true);
});

test("different machine and different cwd do not hide an external process", () => {
  const process = dxk("claude", 703, "/work/external");
  const other = terminal("t3", "claude", null, "/work/other");
  other.address = `other-machine/t3`;
  const otherNative = native("t3", "claude");
  otherNative.address = other.address;
  const rows = merge({
    natives: [otherNative, native("t4", "claude")],
    terminals: [other, terminal("t4", "claude", null, "/work/another")],
    processes: [process],
  });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].external, true);
});

test("ambiguous terminal candidates lose the association, never guess", () => {
  const process = dxk("codex", 704, "/work/codex");
  const rows = merge({
    terminals: [terminal("t5", "codex", process.pid, process.cwd), terminal("t6", "codex", process.pid, process.cwd)],
    processes: [process],
  });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].terminal, null);
  assert.equal(rows[0].association, null);
});

test("provider or cwd mismatch prevents PID-only association", () => {
  const process = dxk("opencode", 705, "/work/actual");
  const rows = merge({
    terminals: [
      terminal("t7", "cursor", process.pid, process.cwd),
      terminal("t8", "opencode", process.pid, "/work/other"),
    ],
    processes: [process],
  });
  assert.equal(rows[0].terminal, null);
});

test("a direct root process can associate when all three facts match", () => {
  const process = dxk("codex", 706, "/work/root");
  const term = terminal("t9", "codex", null, process.cwd);
  term.pid = process.pid;
  const rows = merge({ terminals: [term], processes: [process] });
  assert.equal(rows[0].terminal, `${MACHINE}/t9`);
});

test("identical repeated DXK rows produce one supplement", () => {
  const process = dxk("opencode", 707, "/work/repeat");
  const parsed = parseProcessPresence({ schema_version: 1, agents: [process, process] });
  const rows = merge({ processes: parsed });
  assert.equal(rows.length, 1);
});

test("native Pi remains native; optional future DXK Pi evidence is not activity", () => {
  const process = dxk("pi", 708, "/work/pi");
  const parsed = parseProcessPresence({ schema_version: 1, agents: [process] });
  const rows = merge({
    natives: [native("t10", "pi")],
    terminals: [terminal("t10", "pi", process.pid, process.cwd)],
    processes: parsed,
  });
  assert.deepEqual(rows, []);
});
