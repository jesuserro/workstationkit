// Read-only supplement to Herdr's built-in Agents mod. Native OSC status stays
// authoritative; these rows only repeat DevXKit's process-presence evidence.
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { agents, terminals, exec, theme, window, checking } from "herdr";
import { mergeProcessPresence, parseProcessPresence } from "./fallback.js";

const MACHINE = @WSL_MACHINE@;
const REFRESH_MS = 10000;
const FRESH_MS = 25000;
const EXEC_TIMEOUT_MS = 8000;

function projectLabel(row) {
  if (row.project) return row.project;
  const path = row.repo_root ?? row.cwd;
  return path?.split("/").filter(Boolean).at(-1) ?? "unassociated process";
}

export default class AgentProcesses extends View {
  init(_props, cx) {
    this.processes = [];
    this.updatedAt = 0;
    this.error = null;
    this.busy = false;
    this.refresh(cx);
    cx.timer.every(REFRESH_MS, (cx) => {
      if (window()?.visible) this.refresh(cx);
    });
  }

  refresh(cx) {
    // `herdr-app check` must not start even this read-only host command.
    if (this.busy || checking()) return;
    this.busy = true;
    cx.spawn(async (cx) => {
      try {
        const result = await exec("devxkit", ["agent", "status", "--json"], {
          on: MACHINE,
          timeout: EXEC_TIMEOUT_MS,
        });
        if (result.code !== 0) throw new Error("agent status unavailable");
        const processes = parseProcessPresence(JSON.parse(result.stdout));
        this.processes = processes;
        this.updatedAt = Date.now();
        this.error = null;
      } catch {
        // Never leave stale or malformed evidence on screen as if it were live.
        this.processes = [];
        this.updatedAt = 0;
        this.error = "Process evidence unavailable";
      } finally {
        this.busy = false;
        cx.notify();
      }
    });
  }

  row(row, t) {
    const presence = row.presence === "UNKNOWN" ? "present · state unknown" : "process present";
    const association = row.terminal ? `Native terminal ${row.terminal}` : "No proven native terminal";
    return h_flex()
      .id(row.id)
      .h(34)
      .mx(8)
      .px(8)
      .gap(8)
      .flex_none()
      .items_center()
      .rounded(7)
      .text_color(t.muted)
      .tooltip(`${association}. DevXKit ${row.presence}; process presence is not working/idle status.`)
      .child(div().w(7).h(7).flex_none().rounded(4).border(1.5).border_color(t.dim))
      .child(v_flex().flex_1().min_w(0)
        .child(div().truncate().text_size(12).text_color(t.foreground).child(row.label))
        .child(div().truncate().text_size(10.5).text_color(t.dim).child(projectLabel(row))))
      .child(div().flex_none().text_size(10).text_color(t.dim).child(presence));
  }

  render(_cx) {
    const t = theme();
    const fresh = this.updatedAt > 0 && Date.now() - this.updatedAt <= FRESH_MS;
    const rows = fresh
      ? mergeProcessPresence(agents(), terminals(), this.processes, MACHINE)
      : [];
    const message = this.error ?? (fresh ? null : "Waiting for process evidence");
    return v_flex()
      .size_full()
      .min_h(0)
      .bg(t.chrome)
      .border_t(1)
      .border_color(t.border)
      .child(h_flex()
        .px(16)
        .h(34)
        .pt(10)
        .pb(4)
        .flex_none()
        .items_center()
        .justify_between()
        .child(div().text_size(11.5).font_medium().text_color(t.dim).child("Agent processes"))
        .child(div().text_size(9.5).text_color(t.dim).child("presence · not activity")))
      .when(Boolean(message), (el) => el.child(div().px(12).pb(4).text_size(11).text_color(t.dim).child(message)))
      .when(!message && rows.length === 0, (el) => el.child(
        div().px(12).pb(4).text_size(11).text_color(t.dim).child("No unreported agent processes."),
      ))
      .child(v_flex()
        .id("agent-process-list")
        .flex_1()
        .min_h(0)
        .overflow_y_scrollbar()
        .mode("always")
        .children(rows.map((row) => this.row(row, t))));
  }
}
