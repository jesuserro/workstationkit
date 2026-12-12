import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import * as herdr from "herdr";

const { closeOverlay, props, run, shared, theme } = herdr;

const groups = [
  ["Engineering", [
    ["capacity", "Capacity"],
    ["metro", "Metro"],
    ["mission-control", "Mission Control"],
    ["resource-economy", "Agent Usage"],
    ["herdr-powertools", "Power Tools"],
  ]],
  ["Knowledge", [["knowledge", "Knowledge"]]],
  ["Infrastructure", [
    ["operations-lab", "Health"],
    ["android-devices", "Android Devices", true],
    ["synology-nas", "Synology NAS", true],
  ]],
  ["Labs", [
    ["herdr-t3", "T3"],
    ["board", "Board"],
    ["supervision", "Supervision", true],
    ["git-history-lab", "Git History", true],
    ["timeline-lab", "Timeline", true],
  ]],
];
const layouts = groups.flatMap(([, items]) => items);

function installedLayouts() {
  try {
    const names = herdr.layouts?.();
    return Array.isArray(names) ? names : [];
  } catch {
    return [];
  }
}

export default class Layouts extends View {
  group = "All";

  render() {
    const t = theme();
    const active = shared("layout");
    const overlay = props()?.overlay;
    if (!overlay) {
      const label = layouts.find(([id]) => id === active)?.[1] ?? active ?? "Layouts";
      return div().id("cockpit-layouts").size_full().flex().items_center().justify_center()
        .cursor_pointer().text_color(t.foreground)
        .on_click(() => run("mod.open", { name: "wsk-layouts" })).child(label + " ▾");
    }

    const tabs = h_flex().gap(4);
    for (const group of ["All", ...groups.map(([name]) => name)]) {
      tabs.child(div().id("filter-" + group).flex_none().px(5).py(7).text_size(12)
        .flex().justify_center().rounded(4).cursor_pointer()
        .bg(group === this.group ? t.selection : t.background).text_color(t.foreground)
        .on_click((_, cx) => {
          this.group = group;
          cx.notify();
        }).child(group));
    }

    const items = this.group === "All" ? layouts : groups.find(([name]) => name === this.group)[1];
    const installed = installedLayouts();
    const list = v_flex().flex_1().min_h(0).gap(3).overflow_y_scrollbar();
    for (const [id, label, optional] of items) {
      if (optional && !installed.includes(id)) continue;
      list.child(div().id(id).px(8).py(7).rounded(4).cursor_pointer()
        .bg(id === active ? t.selection : t.background).text_color(t.foreground)
        .on_click(() => {
          closeOverlay(overlay);
          if (id !== active) run("layout.switch", { name: id });
        }).child((id === active ? "✓ " : "") + label));
    }
    return v_flex().size_full().p(10).gap(6).child(tabs).child(list);
  }
}
