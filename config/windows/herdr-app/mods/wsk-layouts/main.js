import { View, div } from "gpui-kit";
import { v_flex } from "gpui-base";
import { closeOverlay, props, run, shared, theme } from "herdr";

const layouts = [
  ["capacity", "Capacity", "Ctrl+Shift+F8"],
  ["metro", "Metro", "Ctrl+Shift+F7"],
  ["mission-control", "Mission Control", "Ctrl+Shift+F10"],
  ["operations-lab", "Health", "Ctrl+Shift+F11"],
];

export default class Layouts extends View {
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
    const picker = v_flex().p(12).gap(4);
    for (const [id, label, key] of layouts) {
      picker.child(div().id(id).px(10).py(7).rounded(4).cursor_pointer()
        .bg(id === active ? t.selection : t.background).text_color(t.foreground)
        .on_click(() => {
          closeOverlay(overlay);
          if (id !== active) run("layout.switch", { name: id });
        }).child(`${id === active ? "✓ " : ""}${label}  ·  ${key}`));
    }
    return picker;
  }
}
