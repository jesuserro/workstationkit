// Read-only WSK presence rows for the upstream native Agents panel.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { agents, terminals, exec, window, checking } from "herdr";
import { mergeProcessPresence, parseProcessPresence } from "./wsk-fallback.js";

const MACHINE = @WSL_MACHINE@;
const REFRESH_MS = 10000;
const FRESH_MS = 25000;

function refresh(view, cx) {
  if (view.wskBusy || checking()) return;
  view.wskBusy = true;
  cx.spawn(async (cx) => {
    try {
      const result = await exec("devxkit", ["agent", "status", "--json"], { on: MACHINE, timeout: 8000 });
      if (result.code !== 0) throw new Error("unavailable");
      view.wskProcesses = parseProcessPresence(JSON.parse(result.stdout));
      view.wskUpdated = Date.now();
    } catch {
      view.wskProcesses = [];
      view.wskUpdated = 0;
    } finally {
      view.wskBusy = false;
      cx.notify();
    }
  });
}

export function initPresence(view, cx) {
  view.wskProcesses = [];
  view.wskUpdated = 0;
  view.wskBusy = false;
  refresh(view, cx);
  cx.timer.every(REFRESH_MS, (cx) => {
    if (window()?.visible) refresh(view, cx);
  });
}

export function presenceRows(view, t, collapsed) {
  if (!view.wskUpdated || Date.now() - view.wskUpdated > FRESH_MS) return [];
  // Ignore unrelated provider daemons/home processes unless actually associated
  // with a native terminal. No identity or activity is inferred from a title.
  const rows = mergeProcessPresence(agents(), terminals(), view.wskProcesses, MACHINE)
    .filter(row => row.project || row.repo_root || row.terminal);
  if (!rows.length) return [];
  if (collapsed) return rows.map(row => div().id(row.id).h(26).mx(6)
    .text_size(10).text_color(t.dim).tooltip("Verified process; activity unknown").child("?"));
  return [
    div().px(8).pt(8).pb(4).text_size(11).font_medium().text_color(t.dim).child("Present · status unknown"),
    ...rows.map(row => h_flex().id(row.id).h(30).px(8).gap(8).items_center().flex_none()
      .tooltip("Verified DXK process; provider has not reported native activity")
      .child(div().size(7).rounded(4).border(1.5).border_color(t.dim))
      .child(v_flex().flex_1().min_w(0)
        .child(div().truncate().text_size(12).text_color(t.foreground).child(row.label))
        .child(div().truncate().text_size(10).text_color(t.dim).child(row.project ?? row.repo_root?.split("/").at(-1) ?? "Native terminal")))
      .child(div().text_size(10).text_color(t.dim).child("Present"))),
  ];
}
