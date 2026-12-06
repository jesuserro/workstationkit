import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { closeOverlay, props, run, shared, theme } from "herdr";
const groups = [
  ["Engineering", [["capacity", "Capacity", "Primary"], ["herdr-powertools", "Power Tools", ""]]],
  ["Source control", [["metro", "Metro", ""]]],
  ["Project management", [["mission-control", "Mission Control", "GitHub"]]],
  ["Agent operations", [["herdr-t3", "T3", ""], ["board", "Board", ""]]],
  ["Resource economy", [["resource-economy", "Agent Usage", ""]]],
  ["Knowledge & governance", [["knowledge", "Knowledge", ""]]],
  ["Infrastructure", [["operations-lab", "Health", ""]]],
];
const layouts=groups.flatMap(([,items])=>items);
export default class Layouts extends View {
  render() {
    const t=theme(), active=shared("layout"), overlay=props()?.overlay;
    if (!overlay) return div().id("cockpit-layouts").size_full().flex().items_center().justify_center().cursor_pointer().text_color(t.foreground).on_click(()=>run("mod.open",{name:"wsk-layouts"})).child((layouts.find(([id])=>id===active)?.[1]??active??"Layouts")+" ▾");
    const picker=v_flex().size_full().p(10).gap(3).overflow_y_scrollbar();
    for (const [group,items] of groups) {
      picker.child(div().px(7).pt(4).text_size(10).text_color(t.muted).font_semibold().child(group.toUpperCase()));
      const row=h_flex().gap(4);
      for(const [id,label,tag] of items)row.child(h_flex().id(id).flex_1().px(8).py(7).gap(5).items_center().rounded(4).cursor_pointer().bg(id===active?t.selection:t.background).text_color(t.foreground).on_click(()=>{closeOverlay(overlay);if(id!==active)run("layout.switch",{name:id});}).child(div().flex_1().child((id===active?"✓ ":"")+label)).child(div().text_size(10).text_color(t.dim).child(tag)));
      picker.child(row);
    }
    return picker;
  }
}
