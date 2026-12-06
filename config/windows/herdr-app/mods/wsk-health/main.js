import { View, div } from "gpui-kit";
import { v_flex } from "gpui-base";
import { exec, theme } from "herdr";

const machine = @WSL_MACHINE@;
const collector = `${@WSL_APP_ROOT@}/mods/wsk-health/storage_health.py`;

export default class Health extends View {
  sample(cx) {
    if (this.busy) return;
    this.busy = true;
    this.report = null;
    this.checkedAt = null;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const result = await exec("python3", [collector], { on: machine, timeout: 24000 });
        if (result.code !== 0 || !result.stdout.trim()) throw new Error("unavailable");
        this.report = result.stdout.trim().split("\n");
        this.checkedAt = Date.now();
        cx.timer.after(120000, (cx) => cx.notify());
      } catch {
        this.report = ["Health unavailable · check the registered WSL Core and interop."];
      } finally {
        this.busy = false;
        cx.notify();
      }
    });
  }

  render() {
    const t = theme();
    const panel = v_flex().p(12).gap(5).text_color(t.foreground);
    panel.child(div().id("sample-health").cursor_pointer().text_color(t.accent)
      .on_click((_, cx) => this.sample(cx)).child(this.busy ? "Checking…" : "Check workstation health"));
    if (this.checkedAt && Date.now() - this.checkedAt >= 120000) {
      panel.child(div().text_color(t.dim).child("Snapshot is stale · check again."));
    }
    for (const line of this.report ?? ["On-demand snapshot. Check again for fresh readings."]) {
      panel.child(div().child(line));
    }
    return panel;
  }
}
