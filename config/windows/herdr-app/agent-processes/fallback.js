// DevXKit process-presence rows for the native Agents supplement.
// No screen, transcript, environment or raw command-line inspection happens here.

export const PROVIDERS = Object.freeze({
  codex: { label: "Codex", programs: ["codex"], apps: ["codex"] },
  claude: { label: "Claude Code", programs: ["claude"], apps: ["claude", "claude-code"] },
  "cursor-agent": { label: "Cursor", programs: ["cursor"], apps: ["cursor", "cursor-agent"] },
  opencode: { label: "OpenCode", programs: ["opencode"], apps: ["opencode"] },
  // Native Pi reports remain visible. DXK versions without Pi discovery simply
  // produce no Pi process rows; this mapping does not claim current DXK support.
  pi: { label: "Pi", programs: ["pi"], apps: ["pi"] },
});

const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);

function providerFor(key, app) {
  // Herdr gives an agent's own OSC app report precedence over process matching.
  for (const [name, provider] of Object.entries(PROVIDERS)) {
    if (provider.apps.includes(app)) return name;
  }
  for (const [name, provider] of Object.entries(PROVIDERS)) {
    if (provider.programs.includes(key)) return name;
  }
  return null;
}

function absolutePath(value) {
  return typeof value === "string" && value.startsWith("/") && value.length <= 4096
    ? value.replace(/\/+$/, "") || "/"
    : null;
}

function cleanText(value, maximum = 512) {
  return typeof value === "string" && value.length <= maximum && !/[\x00-\x1f\x7f]/.test(value)
    ? value
    : null;
}

function samePath(left, right) {
  const a = absolutePath(left), b = absolutePath(right);
  return a !== null && b !== null && a === b;
}

function onMachine(record, machine) {
  if (typeof record?.address !== "string") return false;
  if (machine === null) return !record.address.includes("/");
  return typeof machine === "string" && machine.length > 0
    && record.address.startsWith(`${machine}/`) && record.address.length > machine.length + 1;
}

/** Validate the public DXK schema and retain only evidence used by the panel. */
export function parseProcessPresence(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)
    || payload.schema_version !== 1 || !Array.isArray(payload.agents)) {
    throw new Error("Unsupported DevXKit agent-status schema");
  }
  const processes = new Map();
  const conflicts = new Set();
  for (const row of payload.agents) {
    if (!row || typeof row !== "object" || !own(PROVIDERS, row.agent)
      || !Number.isSafeInteger(row.pid) || row.pid <= 0
      || !Number.isSafeInteger(row.starttime_ticks) || row.starttime_ticks < 0
      || row.identity !== `${row.pid}:${row.starttime_ticks}`
      || !["RUNNING", "UNKNOWN"].includes(row.state)) continue;
    // PID+start is one process regardless of provider labels. Conflicting
    // duplicates are removed instead of becoming two ambiguous panel rows.
    const key = row.identity;
    const process = {
      agent: row.agent,
      pid: row.pid,
      identity: row.identity,
      state: row.state,
      cwd: absolutePath(row.cwd),
      repo_root: absolutePath(row.repo_root),
      project: cleanText(row.project),
    };
    const previous = processes.get(key);
    if (previous && JSON.stringify(previous) !== JSON.stringify(process)) conflicts.add(key);
    else processes.set(key, process);
  }
  return [...processes.entries()]
    .filter(([key]) => !conflicts.has(key))
    .map(([, process]) => process);
}

function liveTerminals(terminals, machine) {
  return (Array.isArray(terminals) ? terminals : [])
    .filter((terminal) => terminal?.state === "live" && onMachine(terminal, machine));
}

function terminalProvider(terminal) {
  return providerFor(terminal?.program?.key, terminal?.report?.app);
}

function associatedTerminal(process, terminals) {
  const candidates = terminals.filter((terminal) => {
    if (terminalProvider(terminal) !== process.agent || process.cwd === null) return false;
    const foreground = terminal.foreground;
    const foregroundMatch = Number.isSafeInteger(foreground?.pid) && foreground.pid === process.pid
      && samePath(foreground.cwd, process.cwd);
    const rootMatch = Number.isSafeInteger(terminal.pid) && terminal.pid === process.pid
      && samePath(terminal.cwd, process.cwd);
    return foregroundMatch || rootMatch;
  });
  return candidates.length === 1 ? candidates[0] : null;
}

function nativeEntries(nativeAgents, terminals, machine) {
  const byAddress = new Map(terminals.map((terminal) => [terminal.address, terminal]));
  return (Array.isArray(nativeAgents) ? nativeAgents : [])
    .filter((agent) => onMachine(agent, machine))
    .map((agent) => ({
      agent,
      terminal: byAddress.get(agent.address) ?? null,
      provider: providerFor(agent.program?.key ?? byAddress.get(agent.address)?.program?.key, agent.app),
    }));
}

function possibleNativeDuplicate(process, entries) {
  // An agent that reports OSC but is not the current foreground process cannot
  // always be PID-matched. Suppress an exact provider+cwd/worktree candidate
  // rather than showing a second row for the same native session.
  return entries.some(({ agent, terminal, provider }) => {
    if (provider !== process.agent || !terminal) return false;
    // Unknown cwd cannot prove that a same-provider process is distinct from
    // the native row, so hiding the supplement is safer than duplicating it.
    if (process.cwd === null || absolutePath(terminal.cwd) === null) return true;
    return samePath(terminal.cwd, process.cwd)
      || (process.repo_root !== null && samePath(terminal.cwd, process.repo_root))
      || (agent.cwd && samePath(agent.cwd, process.cwd));
  });
}

/** Return supplemental rows only. Native Agents retains its own rows and order. */
export function mergeProcessPresence(nativeAgents, nativeTerminals, processes, machine) {
  const terminals = liveTerminals(nativeTerminals, machine);
  const natives = nativeEntries(nativeAgents, terminals, machine);
  const reported = new Set(natives.map(({ agent }) => agent.address));
  const rows = [];
  for (const process of Array.isArray(processes) ? processes : []) {
    const terminal = associatedTerminal(process, terminals);
    if (terminal && reported.has(terminal.address)) continue;
    if (!terminal && possibleNativeDuplicate(process, natives)) continue;
    rows.push({
      id: `process:${process.agent}:${process.identity}`,
      agent: process.agent,
      label: PROVIDERS[process.agent].label,
      project: process.project,
      cwd: process.cwd,
      repo_root: process.repo_root,
      presence: process.state,
      status: null,
      activity: "unknown",
      terminal: terminal?.address ?? null,
      association: terminal ? "pid+provider+cwd" : null,
      external: terminal === null,
    });
  }
  return rows.sort((a, b) => a.label.localeCompare(b.label)
    || (a.project ?? a.repo_root ?? a.cwd ?? "").localeCompare(b.project ?? b.repo_root ?? b.cwd ?? "")
    || a.id.localeCompare(b.id));
}
