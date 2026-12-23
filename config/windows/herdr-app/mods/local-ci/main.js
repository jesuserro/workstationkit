// Local CI: a read-only Capacity panel for DevXKit local CI evidence (observation v1 and v2)
// of every registered worktree on the WSL Core. It shows state, gate-count progress, all
// concurrent active gates, waits and recent history. It never runs CI, never opens logs or
// receipts and never infers success: unavailable or stale evidence is shown as UNKNOWN.
// Data comes from collect.py (same folder), run on the registered WSL machine.
// Native Windows notifications are a separate host script and do not depend on this mod.
import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { spaces, panes, exec, theme, openOverlay, closeOverlay, props } from "herdr";

const MOD = "mods/local-ci";
const MACHINE = @WSL_MACHINE@;
const COLLECTOR = `${@WSL_APP_ROOT@}/mods/local-ci/collect.py`;
const POLL_MS = 8000, DETAIL_POLL_MS = 6000, EXEC_TIMEOUT_MS = 30000;
const DETAIL_WIDTH = 560, DETAIL_HEIGHT = 620;
const CATEGORIES = [["start", "Start"], ["pass", "Pass"], ["fail", "Fail"], ["timeout", "Timeout"],
  ["cancelled", "Cancelled"], ["interrupted", "Interrupted"], ["hold", "HOLD"], ["unknown", "Unknown"]];
const MODES = [["full", "Full"], ["selective", "Selective"], ["composite", "Composite"]];

// 90 s without a fresh collector answer: the shown states are unknown, not the last known ones.
const STALE_S = 90;

const whole = (s) => Math.round(s);
const cachedAge = (d) => dur(Math.max(0, Date.now() / 1000 - (d?.generated_at ?? 0)));
function dur(s) {
  if (s == null || !Number.isFinite(s)) return "—";
  const t = whole(s);
  if (t < 60) return `${t}s`;
  if (t < 3600) return `${Math.floor(t / 60)}m${String(t % 60).padStart(2, "0")}s`;
  return `${Math.floor(t / 3600)}h${String(Math.floor((t % 3600) / 60)).padStart(2, "0")}m`;
}
const wait = (s) => (s == null ? null : s < 10 ? `${s.toFixed(1)}s` : dur(s));
function ago(epoch) {
  if (epoch == null) return "—";
  const s = Math.max(0, Date.now() / 1000 - epoch);
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

function look(status, t) {
  switch (status) {
    case "RUNNING": return { color: t.ansi4, spin: true };
    case "WAITING": return { color: t.ansi6 ?? t.ansi4 };
    case "PASS": return { color: t.ansi2 };
    case "FAIL": case "TIMEOUT": return { color: t.ansi1 };
    case "HOLD": return { color: t.ansi5 };
    case "INTERRUPTED": return { color: t.ansi3 };
    case "CANCELLED": return { color: t.dim };
    case "UNKNOWN": return { color: t.ansi3, ring: true };
    default: return { color: t.dim };
  }
}

const STEP_COLOR = (s, t) => ({
  pass: t.ansi2, reused: t.ansi2, running: t.ansi4, fail: t.ansi1, timeout: t.ansi1, drift: t.ansi1,
  interrupted: t.ansi3, cancelled: t.dim, not_run: t.dim, skipped: t.dim,
}[s] ?? t.ansi3);

function spaceFolder(space) {
  const tabs = new Set(space.tabs.map((x) => x.id));
  return panes().find((p) => tabs.has(p.tab) && p.terminal && p.cwd)?.cwd || space.folder || null;
}

const modeText = (run) => [run.mode, run.execution === "parallel" ? "parallel" : null].filter((x) => x && x !== "unknown").join(" ");

export default class LocalCi extends View {
  init(_initial, cx) {
    const own = props() ?? {};
    this.detail = own.detail ?? null;
    this.data = null;
    this.error = null;
    this.busy = false;
    this.poll(cx);
    cx.timer.every(this.detail ? DETAIL_POLL_MS : POLL_MS, (cx) => this.poll(cx));
    // Live elapsed times advance between samples; idle panels do not redraw.
    cx.timer.every(1000, (cx) => { if (this.live()) cx.notify(); });
  }

  live() {
    return !this.stale() && (this.data?.worktrees ?? []).some((w) => w.status === "RUNNING" || w.status === "WAITING");
  }

  stale() {
    if (!this.data || this.error) return true;
    return Date.now() / 1000 - this.data.generated_at > (this.data.stale_after ?? STALE_S);
  }

  roots() {
    const found = new Set();
    for (const space of spaces()) {
      if (space.machine !== MACHINE) continue;
      const folder = spaceFolder(space);
      if (typeof folder === "string" && folder.startsWith("/")) found.add(folder);
    }
    return [...found].slice(0, 40);
  }

  run(args) {
    return exec("python3", [COLLECTOR, ...args], { on: MACHINE, timeout: EXEC_TIMEOUT_MS });
  }

  poll(cx, force = false) {
    if (this.busy) return;
    this.busy = true;
    const args = ["snapshot", ...this.roots().flatMap((root) => ["--root", root])];
    if (force) args.push("--force");
    cx.spawn(async (cx) => {
      try {
        const result = await this.run(args);
        if (result.code !== 0) throw new Error("collector_failed");
        const doc = JSON.parse(result.stdout);
        if (doc?.kind !== "wsk_local_ci_snapshot" || doc.schema !== 1) throw new Error("collector_schema");
        this.data = doc;
        this.error = typeof doc.unavailable === "string" ? doc.unavailable : null;
      } catch (e) {
        this.error = String(e?.message ?? "unavailable").slice(0, 40);
      } finally {
        this.busy = false;
        cx.notify();
      }
    });
  }

  setPreference(cx, key, value) {
    cx.spawn(async (cx) => {
      try { await this.run(["prefs", "set", `${key}=${value}`]); } catch { /* shown on the next sample */ }
      this.poll(cx, true);
    });
  }

  openDetail(id) {
    openOverlay({ mod: "local-ci", kind: "dialog", width: DETAIL_WIDTH, height: DETAIL_HEIGHT, props: { detail: id } });
  }

  extra(w) {
    const at = w?.observed_at ?? this.data?.generated_at ?? 0;
    return this.stale() ? 0 : Math.max(0, Date.now() / 1000 - at);
  }

  headlineRun(w) {
    const { active = [], current = null } = w.runs ?? {};
    return [...active, current].find((r) => r && r.run_id === w.headline_run) ?? active[0] ?? current ?? null;
  }

  dot(status, t) {
    const s = look(status, t);
    return div().w(14).h(14).flex_none().flex().items_center().justify_center()
      .child(s.spin ? svg(`${MOD}/spinner.svg`).size(12).text_color(s.color).spin(900)
        : s.ring ? div().w(8).h(8).rounded(4).border_1().border_color(s.color)
          : div().w(8).h(8).rounded(4).bg(s.color));
  }

  stepLines(run, t, extra, limit) {
    if (!run) return [];
    const live = run.steps.filter((s) => s.state === "running");
    const waiting = run.steps.filter((s) => s.state === "not_run" && s.wait_reason);
    const rows = [
      ...live.map((s) => ({ key: `r${s.index}`, color: t.ansi4, text: `▶ ${s.step_id ?? `gate ${s.index}`} · ${dur((s.elapsed ?? 0) + extra)}${s.phase === "stopping" ? " · stopping" : ""}` })),
      ...waiting.map((s) => ({ key: `w${s.index}`, color: t.dim, text: `… ${s.step_id ?? `gate ${s.index}`} · waiting for ${s.wait_reason}${s.resources?.length && s.wait_reason === "resource" ? ` (${s.resources.join(", ")})` : ""}` })),
    ];
    const shown = rows.slice(0, limit).map((r) => div().id(`step-${r.key}`).truncate().text_size(10.5).text_color(r.color).child(r.text));
    if (rows.length > limit) shown.push(div().text_size(10.5).text_color(t.dim).child(`+${rows.length - limit} more`));
    return shown;
  }

  row(w, t, stale) {
    const status = stale ? "UNKNOWN" : w.status;
    const s = look(status, t);
    const run = stale ? null : this.headlineRun(w);
    const extra = this.extra(w);
    const counts = run?.counts;
    const live = run && run.state === "live";
    const label = stale ? "UNKNOWN" : this.data?.refreshing ? `${w.label_status} (cached)` : w.label_status;
    const meta = [];
    if (w.branch) meta.push(w.branch);
    if (w.issue) meta.push(`#${w.issue.number}`);
    if (run) meta.push(modeText(run));
    if (live) meta.push(dur((run.elapsed ?? 0) + extra));
    else if (run && (run.wall != null || run.elapsed != null)) meta.push(dur(run.wall ?? run.elapsed));
    if (w.head) meta.push(w.head.slice(0, 7));
    const tooltip = stale ? "Evidence unavailable or stale; state unknown"
      : run?.mode && run.mode !== "full" && status === "PASS" ? "Selective or composite evidence is not a full-gate PASS"
        : w.unavailable ? `Evidence unavailable (${w.unavailable})` : undefined;
    return v_flex().id(`wt-${w.id}`).flex_none().px(8).py(5).gap(1).rounded(7).cursor_pointer()
      .hover((st) => st.bg(t.hover))
      .when(Boolean(tooltip), (e) => e.tooltip(tooltip))
      .on_click(() => this.openDetail(w.id))
      .child(h_flex().gap(6).items_center()
        .child(this.dot(status, t))
        .child(div().flex_1().min_w(0).truncate().font_semibold().text_size(12).child(w.project))
        .when(Boolean(counts && counts.total), (e) => e.child(div().flex_none().text_size(10.5).text_color(t.dim)
          .child(`${counts.passed}/${counts.total}`)))
        .child(div().flex_none().text_size(10.5).font_semibold().text_color(s.color).child(label)))
      .when(meta.length > 0, (e) => e.child(div().pl(20).truncate().text_size(10.5).text_color(t.dim).child(meta.join(" · "))))
      .when(!stale && status === "HOLD" && Boolean(run), (e) => e.child(div().pl(20).truncate().text_size(10.5).text_color(t.ansi5)
        .child(`cleanup unverified · run …${run.run_id.slice(-6)}`)))
      .when(!stale && w.reasons?.includes("other_revision") && Boolean(run), (e) => e.child(div().pl(20).truncate().text_size(10.5).text_color(t.dim)
        .child(`last: ${run.label} on ${run.head.slice(0, 7)} (other revision)`)))
      .children(this.stepLines(run, t, extra, 4).map((line) => div().pl(20).child(line)));
  }

  headerSummary(d, stale) {
    if (stale) return "unknown";
    const c = d.totals ?? {};
    const parts = [];
    if (c.running) parts.push(`${c.running} running`);
    if (c.waiting) parts.push(`${c.waiting} waiting`);
    if (c.hold) parts.push(`${c.hold} HOLD`);
    const attention = (c.fail ?? 0) + (c.timeout ?? 0) + (c.interrupted ?? 0);
    if (attention) parts.push(`${attention} attention`);
    return parts.length ? parts.join(" · ") : "idle";
  }

  iconButton(id, icon, t, tooltip, onClick, color) {
    return div().id(id).w(22).h(22).flex_none().flex().items_center().justify_center().rounded(5).cursor_pointer()
      .tooltip(tooltip).text_color(color ?? t.muted).hover((s) => s.bg(t.raised).text_color(t.foreground))
      .on_click((_e, cx) => { cx.stop_propagation(); onClick(cx); })
      .child(svg(`${MOD}/${icon}`).size(13));
  }

  bell(t) {
    const prefs = this.data?.preferences, alive = this.data?.notifier?.alive;
    const on = prefs?.enabled !== false;
    const tip = !on ? "Windows notifications off: click to turn on"
      : alive ? "Windows notifications on: click to turn off"
        : "Notifications on, but the Windows notifier is not running. Start Herdr-LocalCI-Notifier.";
    return this.iconButton("lci-bell", on ? "bell.svg" : "bell-off.svg", t, tip,
      (cx) => this.setPreference(cx, "enabled", on ? "false" : "true"), on ? (alive ? t.foreground : t.ansi3) : t.dim);
  }

  panel(t) {
    const d = this.data, stale = this.stale();
    const all = d?.worktrees ?? [];
    const shown = all.filter((w) => w.status !== "IDLE" || (w.runs?.history?.length ?? 0) > 0 || w.unavailable);
    const hidden = all.length - shown.length;
    return v_flex().id("local-ci").size_full().min_h(0).overflow_hidden().bg(t.background).text_color(t.foreground).text_size(12)
      .rounded(10).border_1().border_color(t.border)
      .child(h_flex().h(32).flex_none().pl(12).pr(6).gap(8).items_center().border_b(1).border_color(t.border)
        .child(div().font_semibold().text_size(12).child("Local CI"))
        .child(div().flex_1().min_w(0).truncate().text_size(10.5).text_color(t.dim).child(d ? this.headerSummary(d, stale) : "…"))
        .child(this.bell(t))
        .child(this.iconButton("lci-refresh", "refresh.svg", t, "Refresh now", (cx) => this.poll(cx, true))))
      .when(stale && Boolean(d || this.error), (e) => e.child(div().px(12).py(4).text_size(10.5).text_color(t.ansi3)
        .child(this.error ? `Evidence unavailable (${this.error}). States are unknown.` : "Evidence is stale. States are unknown.")))
      .when(!stale && Boolean(d?.refreshing), (e) => e.child(div().px(12).py(4).text_size(10.5).text_color(t.ansi3)
        .child(`Cached snapshot from ${cachedAge(d)} ago; another refresh is in progress.`)))
      .child(v_flex().id("local-ci-list").flex_1().min_h(0).overflow_y_scrollbar().p(4).gap(2)
        .children(shown.map((w) => this.row(w, t, stale)))
        .when(!d && !this.error, (e) => e.child(div().p(8).text_color(t.dim).child("Reading local CI evidence…")))
        .when(Boolean(d) && shown.length === 0, (e) => e.child(div().p(8).text_color(t.dim).child("No local CI runs recorded yet")))
        .when(hidden > 0, (e) => e.child(div().px(8).py(4).text_size(10.5).text_color(t.dim)
          .child(`${hidden} worktree${hidden === 1 ? "" : "s"} without CI evidence`))));
  }

  // ---- details dialog

  kv(label, value, t, color) {
    return h_flex().gap(8).items_start()
      .child(div().w(150).flex_none().text_size(11).text_color(t.dim).child(label))
      .child(div().flex_1().min_w(0).text_size(11).text_color(color ?? t.foreground).child(value ?? "—"));
  }

  section(title, t) {
    return div().pt(8).pb(2).text_size(10.5).font_semibold().text_color(t.muted).child(title);
  }

  stepRow(s, t, extra) {
    const color = STEP_COLOR(s.state, t);
    const time = s.state === "running" ? dur((s.elapsed ?? 0) + extra)
      : s.executed != null ? dur(s.executed) : s.reused != null ? `reused ${dur(s.reused)}` : "—";
    const notes = [];
    if (s.state === "not_run" && s.wait_reason) notes.push(`waiting for ${s.wait_reason}`);
    if (s.needs?.length) notes.push(`after ${s.needs.join(", ")}`);
    if (s.group) notes.push(`group ${s.group}`);
    if (s.resources?.length) notes.push(`resources ${s.resources.join(", ")}`);
    const waits = [["dependency", s.dependency_wait], ["resource", s.resource_wait], ["slot", s.slot_wait]]
      .filter(([, v]) => v != null && v > 0).map(([k, v]) => `${k} wait ${wait(v)}`);
    if (waits.length) notes.push(waits.join(" · "));
    if (s.phase === "stopping") notes.push("stopping");
    if (s.process_state && s.process_state !== "live" && s.state === "running") notes.push(`process ${s.process_state}`);
    return v_flex().id(`gate-${s.index}`).flex_none().py(2).gap(0)
      .child(h_flex().gap(6).items_center()
        .child(div().w(8).h(8).flex_none().rounded(4).bg(color))
        .child(div().flex_1().min_w(0).truncate().text_size(11.5).child(s.step_id ?? `gate ${s.index}`))
        .child(div().flex_none().text_size(10.5).text_color(color).child(s.state.replace("_", " ")))
        .child(div().w(54).flex_none().text_right().text_size(10.5).text_color(t.dim).child(time)))
      .when(notes.length > 0, (e) => e.child(div().pl(14).text_size(10.5).text_color(t.dim).child(notes.join(" · "))));
  }

  toggles(t, items, prefix, current) {
    return h_flex().gap(4).flex_wrap().children(items.map(([key, name]) => {
      const on = current?.[key] === true;
      return div().id(`pref-${prefix}${key}`).px(7).h(20).flex().items_center().rounded(4).text_size(10.5).cursor_pointer()
        .bg(on ? t.selected : t.raised).text_color(on ? t.foreground : t.dim)
        .on_click((_e, cx) => this.setPreference(cx, `${prefix}${key}`, on ? "false" : "true"))
        .child(name);
    }));
  }

  detailPanel(t) {
    const d = this.data, stale = this.stale();
    const w = (d?.worktrees ?? []).find((x) => x.id === this.detail);
    const close = () => closeOverlay(props().overlay);
    const frame = (body) => v_flex().id("local-ci-detail").w(DETAIL_WIDTH).h(DETAIL_HEIGHT).overflow_hidden().bg(t.background)
      .text_color(t.foreground).text_size(12)
      .child(h_flex().h(40).flex_none().pl(14).pr(8).gap(8).items_center().border_b(1).border_color(t.border)
        .child(div().flex_1().min_w(0).truncate().font_semibold().child(w ? `${w.project} · ${w.branch ?? "detached"}` : "Local CI"))
        .child(this.iconButton("detail-close", "close.svg", t, "Close", close)))
      .child(v_flex().id("local-ci-detail-body").flex_1().min_h(0).overflow_y_scrollbar().px(14).py(8).gap(3).children(body));
    if (!w) return frame([div().py(8).text_color(t.dim).child(d ? "This worktree is no longer registered." : "Reading local CI evidence…")]);

    const status = stale ? "UNKNOWN" : w.status, s = look(status, t);
    const run = stale ? null : this.headlineRun(w), extra = this.extra(w);
    const body = [];
    body.push(h_flex().gap(8).items_center().child(this.dot(status, t))
      .child(div().font_semibold().text_color(s.color).child(stale ? "UNKNOWN" : d?.refreshing ? `${w.label_status} (cached)` : w.label_status))
      .child(div().text_size(11).text_color(t.dim).child(stale ? "evidence unavailable or stale" : w.unavailable ? `evidence unavailable (${w.unavailable})` : d?.refreshing ? `cached snapshot from ${cachedAge(d)} ago` : "")));
    body.push(this.section("IDENTITY", t));
    body.push(this.kv("Worktree", w.id, t));
    body.push(this.kv("Project / branch", `${w.project} · ${w.branch ?? "detached"}`, t));
    body.push(this.kv("Revision", w.head ? w.head.slice(0, 12) : null, t));
    body.push(this.kv("Issue", w.issue ? `#${w.issue.number} (from branch name, not proven)` : "not attributed", t, w.issue ? t.foreground : t.dim));
    body.push(this.kv("Agent", "none recorded", t, t.dim));
    if (run) {
      body.push(this.section(`RUN ${run.run_id}`, t));
      body.push(this.kv("Mode", `${run.mode}${run.execution === "parallel" ? " · parallel" : run.execution === "sequential" ? " · sequential" : ""}`, t));
      body.push(this.kv("State", `${run.state} · result ${run.result}`, t));
      if (!run.matches_head) body.push(this.kv("Revision match", "not the worktree HEAD", t, t.ansi3));
      body.push(this.kv("Started", ago(run.started), t));
      const live = run.state === "live";
      body.push(this.kv(live ? "Elapsed (wall)" : "Wall", dur(live ? (run.elapsed ?? 0) + extra : run.wall ?? run.elapsed), t));
      body.push(this.kv("Executed gates (aggregate)", dur(run.executed), t));
      body.push(this.kv("Reused gates (aggregate)", dur(run.reused), t));
      if (run.execution === "parallel" || run.dag_estimate != null) {
        body.push(this.kv("Dependency-path estimate", run.dag_estimate != null ? `${dur(run.dag_estimate)} (declared DAG lower bound, not observed)` : "unavailable", t));
        body.push(this.kv("Observed critical path", run.observed_critical_path != null ? dur(run.observed_critical_path) : "unavailable", t));
      }
      if (run.limits) {
        const caps = (o) => Object.entries(o).map(([k, v]) => `${k}:${v}`).join(" ") || "none";
        body.push(this.kv("Limits", `max parallel ${run.limits.max_parallel} · groups ${caps(run.limits.groups)} · resources ${caps(run.limits.resources)}`, t));
      }
      body.push(this.kv("Cleanup", run.cleanup ?? "not recorded", t, run.cleanup === "unknown" ? t.ansi5 : t.foreground));
      if (run.cleanup === "unknown") body.push(div().text_size(11).text_color(t.ansi5).child(`HOLD: cleanup is unverified for run …${run.run_id.slice(-6)}. Check this worktree before another run.`));
      if (run.mode !== "full") body.push(div().text_size(11).text_color(t.dim).child("Selective or composite evidence is not a full-gate PASS."));
      const c = run.counts;
      body.push(this.section(`GATES ${c.passed}/${c.total} passed${c.running ? ` · ${c.running} running` : ""}${c.waiting ? ` · ${c.waiting} waiting` : ""}${c.failed ? ` · ${c.failed} failed` : ""}`, t));
      for (const step of run.steps) body.push(this.stepRow(step, t, extra));
      if (run.steps_truncated) body.push(div().text_size(10.5).text_color(t.dim).child("Gate list truncated."));
    }
    body.push(this.section("RECENT RUNS", t));
    for (const h of w.runs?.history ?? []) {
      const hs = look(h.status, t);
      body.push(h_flex().id(`hist-${h.run_id}`).gap(6).items_center().py(1)
        .child(div().w(8).h(8).flex_none().rounded(4).bg(hs.color))
        .child(div().w(110).flex_none().text_size(11).text_color(hs.color).child(h.label))
        .child(div().flex_1().min_w(0).truncate().text_size(10.5).text_color(t.dim)
          .child(`${modeText(h)} · ${h.counts.passed}/${h.counts.total} · wall ${dur(h.wall ?? h.elapsed)} · executed ${dur(h.executed)} · ${h.head.slice(0, 7)}${h.matches_head ? "" : " (other revision)"}`))
        .child(div().flex_none().text_size(10.5).text_color(t.dim).child(ago(h.started))));
    }
    if (!(w.runs?.history ?? []).length) body.push(div().text_size(11).text_color(t.dim).child("No runs recorded."));
    if (w.history_truncated || (w.reasons ?? []).includes("scan_truncated")) body.push(div().text_size(10.5).text_color(t.dim).child("Older runs are not shown."));
    const problems = Object.entries(w.problems ?? {});
    if (problems.length) body.push(div().text_size(10.5).text_color(t.ansi3).child(`Evidence problems: ${problems.map(([k, v]) => `${k} ${v}`).join(", ")}`));

    const prefs = d?.preferences;
    body.push(this.section("WINDOWS NOTIFICATIONS", t));
    body.push(div().text_size(10.5).text_color(d?.notifier?.alive ? t.dim : t.ansi3)
      .child(d?.notifier?.alive ? "Notifier running. Toasts are independent of Herdr and agents." : "Notifier not running: no toasts until Herdr-LocalCI-Notifier is started."));
    body.push(this.toggles(t, [["enabled", "Notifications"], ["sound", "Sound"]], "", { enabled: prefs?.enabled !== false, sound: prefs?.sound === true }));
    body.push(this.toggles(t, CATEGORIES, "categories.", prefs?.categories));
    body.push(this.toggles(t, MODES, "modes.", prefs?.modes));
    return frame(body);
  }

  render() {
    const t = theme();
    return this.detail ? this.detailPanel(t) : this.panel(t);
  }
}
