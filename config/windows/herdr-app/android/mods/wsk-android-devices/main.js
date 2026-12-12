import { View, div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { checking, exec, props, spaces, theme } from "herdr";

const script = @ANDROID_SCRIPT@;
const root = "/sdcard";
const modelKey = model => model?.toUpperCase().replace(/_/g, "-");

function button(id, label, action) {
  const t = theme();
  return div().id(id).px(8).py(5).rounded(5).cursor_pointer().bg(t.surface)
    .text_color(t.accent).on_click(action).child(label);
}

export default class Android extends View {
  init(p, cx) {
    this.labels = p?.labels ?? props()?.labels ?? {};
    this.devices = [];
    this.entries = [];
    this.listingReady = false;
    this.path = root;
    this.status = "Waiting to refresh";
    this.filesStatus = "Select a connected device";
    if (!checking()) this.refresh(cx);
  }

  async query(action, target, path) {
    const args = ["-NoProfile", "-NonInteractive", "-File", script, "-Action", action];
    if (target) args.push("-Target", target);
    if (path) args.push("-DirectoryToken", encodeURIComponent(path));
    const result = await exec("powershell.exe", args, { on: null, timeout: action === "Devices" ? 18000 : 12000 });
    if (result.code !== 0) throw new Error("Windows helper exit " + result.code);
    const text = result.stdout.trim().replace(/^\uFEFF/, "");
    if (!text) throw new Error("Windows helper returned no output");
    let response;
    try { response = JSON.parse(text); } catch { throw new Error("Windows helper returned invalid JSON"); }
    if (!response || typeof response !== "object" || typeof response.State !== "string") {
      throw new Error("Windows helper returned an unexpected schema");
    }
    return response;
  }

  // Fallback is set only for a transport merged by validated hardware identity.
  async queryDevice(action, device, path) {
    const response = await this.query(action, device.Target, path);
    if (!device.Fallback || !["DISCONNECTED", "OFFLINE"].includes(response.State)) return response;
    return this.query(action, device.Fallback, path);
  }

  refresh(cx) {
    if (this.refreshing) return;
    this.refreshing = true;
    this.status = "Refreshing devices…";
    cx.notify();
    cx.spawn(async cx => {
      try {
        const response = await this.query("Devices");
        const devices = response.Devices ?? [];
        const seen = new Set(devices.map(d => modelKey(d.Model)));
        const occurrences = new Map();
        for (const [index, device] of devices.entries()) {
          const key = modelKey(device.Model);
          const base = (key && Object.hasOwn(this.labels, key) ? this.labels[key] : device.Model) ?? ("Device " + (index + 1));
          const count = (occurrences.get(key) ?? 0) + 1;
          occurrences.set(key, count);
          device.label = key && devices.filter(d => modelKey(d.Model) === key).length > 1 ? base + " · " + count : base;
          device.ordinal = index + 1;
        }
        this.devices = devices.concat(Object.entries(this.labels).filter(([key]) => !seen.has(key))
          .map(([, label]) => ({ label, State: response.RefreshedAt ? "NOT SEEN" : "UNKNOWN" })));
        this.status = response.Reason ?? response.State;
        this.versions = response.ToolVersions;
        this.refreshedAt = response.RefreshedAt;
        const current = devices.find(d => this.target && d.Target === this.target && d.State === "CONNECTED");
        if (current) this.device = current;
        else if (this.target) this.select(null, cx);
        for (const device of devices.filter(d => d.State === "CONNECTED" && d.Target)) {
          try {
            const health = await this.queryDevice("Health", device);
            device.health = health.Data;
            if (health.State !== "CONNECTED") device.healthStatus = health.State;
            else device.healthAt = new Date();
          } catch { device.healthStatus = "Unavailable"; }
          cx.notify();
        }
      } catch (error) {
        this.status = "Windows diagnostic unavailable · " + (String(error?.message).startsWith("Windows helper")
          ? error.message : "exec rejected or timed out");
        this.devices = [];
        this.versions = null;
        this.refreshedAt = null;
        this.select(null, cx);
      } finally {
        this.refreshing = false;
        cx.notify();
      }
    });
  }

  select(device, cx) {
    this.target = device?.Target;
    this.device = device;
    this.path = root;
    this.entries = [];
    this.listingReady = false;
    this.truncated = false;
    this.browsing = false;
    this.filesStatus = "Select a connected device";
    if (device) this.browse(root, cx);
    else cx.notify();
  }

  browse(path, cx) {
    if (!this.target || this.browsing) return;
    const target = this.target;
    const device = this.device;
    const request = {};
    this.fileRequest = request;
    this.browsing = true;
    this.listingReady = false;
    this.filesStatus = "Reading…";
    cx.notify();
    cx.spawn(async cx => {
      try {
        const response = await this.queryDevice("Directory", device, path);
        if (this.fileRequest !== request || this.target !== target) return;
        if (response.State !== "CONNECTED") {
          this.filesStatus = response.Reason ?? response.State;
          if (["DISCONNECTED", "OFFLINE", "UNAUTHORIZED"].includes(response.State)) this.entries = [];
          return;
        }
        this.path = path;
        this.entries = (response.Entries ?? []).sort((a, b) => a.Kind === b.Kind
          ? a.Name.localeCompare(b.Name) : a.Kind === "folder" ? -1 : 1);
        this.listingReady = true;
        this.truncated = response.Truncated;
        this.filesStatus = this.entries.length + (this.truncated ? "+ entries" : " entries");
      } catch {
        if (this.fileRequest === request) this.filesStatus = "Directory unavailable";
      } finally {
        if (this.fileRequest === request) {
          this.browsing = false;
          cx.notify();
        }
      }
    });
  }

  mirror(device, cx) {
    if (this.mirroring) return;
    this.mirroring = true;
    this.status = "Opening scrcpy…";
    cx.notify();
    cx.spawn(async cx => {
      try {
        const response = await this.queryDevice("Mirror", device);
        this.status = response.Result ?? response.Reason ?? response.State;
      } catch { this.status = "Mirror unavailable"; }
      finally { this.mirroring = false; cx.notify(); }
    });
  }

  render() {
    const t = theme();
    const text = s => div().child(s);
    const muted = s => text(s).text_size(12).text_color(t.dim);
    const gauge = (label, fraction, color) => v_flex().gap(4)
      .child(muted(label)).child(div().h(5).w_full().rounded(2).bg(t.surface)
        .child(div().h_full().rounded(2).bg(color).w(Math.max(0, Math.min(1, fraction ?? 0)) * 100 + "%")));
    const devices = v_flex().w(310).h_full().justify_start().flex_none().min_h(0).overflow_y_scrollbar().p(14).gap(10)
      .border_r(1).border_color(t.border)
      .child(h_flex().items_center().child(text("Android Devices").flex_1().font_semibold())
        .child(button("android-refresh", "Refresh", (_, cx) => this.refresh(cx))))
      .child(muted(this.status))
      .child(muted("ADB " + (this.versions?.Adb ?? "—") + " · scrcpy " + (this.versions?.Scrcpy ?? "—")))
      .child(muted(this.refreshedAt ? "Devices refreshed " + new Date(this.refreshedAt).toLocaleTimeString() : "Device refresh pending"));

    for (const [index, device] of (this.devices.length ? this.devices : Object.values(this.labels)
      .map(label => ({ label, State: "UNCHECKED" }))).entries()) {
      const current = Boolean(this.target && device.Target === this.target);
      const connected = device.State === "CONNECTED" && Boolean(device.Target);
      const h = device.health;
      const storage = h?.StorageTotalKiB > 0 && h.StorageFreeKiB != null;
      const free = storage ? h.StorageFreeKiB / h.StorageTotalKiB : null;
      const gib = kib => (kib / 1024 ** 2).toFixed(1);
      const card = v_flex().gap(6).p(9).rounded(5).border(1).border_color(current ? t.accent : t.border)
        .child(text(device.label).font_semibold())
        .child(text(device.State + " · " + (device.Connection ?? "Unknown")).text_color(connected ? t.ansi2 : t.dim))
        .child(gauge("Battery · " + (h?.BatteryPercent == null ? "—" : h.BatteryPercent + "%")
          + (h?.BatteryState ? " · " + h.BatteryState : ""), h?.BatteryPercent / 100 || 0, t.ansi2))
        .child(gauge(storage ? gib(h.StorageFreeKiB) + " / " + gib(h.StorageTotalKiB)
          + " GiB free · " + Math.round(free * 100) + "% free" : "Storage · Unknown",
          free, t.accent))
        .child(muted((h?.BatteryC == null ? "— °C" : h.BatteryC + " °C") + " · Wi-Fi "
          + (h?.WifiEnabled == null ? "unknown" : h.WifiEnabled ? "enabled" : "disabled")))
        .child(muted(h ? "Android " + (h.Android ?? "—") + " · API " + (h.Api ?? "—") : device.healthStatus ?? "Health unavailable"))
        .child(muted(device.healthAt ? "Health read " + device.healthAt.toLocaleTimeString() : "Awaiting health"));
      if (connected) card.child(h_flex().gap(6)
        .child(button("android-select-" + index, current ? "Selected" : "Select", (_, cx) => {
          if (!current) this.select(device, cx);
        }))
        .child(button("android-mirror-" + index, "Mirror", (_, cx) => this.mirror(device, cx))));
      devices.child(card);
    }

    const selected = this.devices.find(d => this.target && d.Target === this.target && d.State === "CONNECTED");
    const parent = this.path === root ? null : this.path.slice(0, this.path.lastIndexOf("/"));
    const activeSpace = spaces().find(space => space.active);
    const activeTab = activeSpace?.tabs?.find(tab => tab.active);
    const terminalLabel = "Host terminal" + (activeTab?.name ? " · " + activeTab.name : "");
    const workspace = v_flex().flex_1().h_full().justify_start().min_w(0).min_h(0).p(14).gap(8)
      .child(text(selected ? selected.label + " · Shared storage" : "Shared storage").font_semibold().text_size(17))
      .child(h_flex().gap(6).items_center()
        .when(Boolean(parent), row => row.child(button("android-root", "/sdcard", (_, cx) => this.browse(root, cx))))
        .child(h_flex().min_w(0).flex_1().overflow_x_scrollbar()
          .child(text(this.path).flex_none().whitespace_nowrap()))
        .when(Boolean(selected), row => row.child(button("android-files-refresh", "Reload", (_, cx) => this.browse(this.path, cx)))))
      .child(muted(this.filesStatus));
    const columns = h_flex().items_stretch().flex_1().min_h(0).w_full().gap(12);
    for (const kind of ["folder", "file"]) {
      const folders = kind === "folder";
      const pane = v_flex().h_full().min_h(0).min_w(0).gap(5);
      if (folders) pane.w(220).flex_none().pr(10).border_r(1).border_color(t.border);
      else pane.flex_1();
      pane.child(text(folders ? "Folders" : "Files").text_size(14).font_semibold());
      const list = v_flex().flex_1().min_h(0).overflow_y_scrollbar().gap(2);
      if (folders && parent) list.child(button("android-up", "↑ Parent folder", (_, cx) => this.browse(parent, cx)));
      const entries = this.entries.filter(entry => entry.Kind === kind);
      if (this.listingReady && !entries.length) {
        list.child(muted(this.truncated ? "More entries may be outside this listing"
          : folders ? "No subfolders" : "No files"));
      }
      entries.forEach((entry, index) => {
        const row = div().px(7).py(5).rounded(4).text_size(14).truncate().tooltip(entry.Name).child(entry.Name);
        if (folders) row.id("android-folder-" + index).cursor_pointer().hover(x => x.bg(t.surface))
          .on_click((_, cx) => this.browse(this.path + "/" + entry.Name, cx));
        list.child(row);
      });
      columns.child(pane.child(list));
    }
    return h_flex().size_full().min_h(0).items_stretch().text_color(t.foreground)
      .child(devices)
      .child(workspace.child(columns).child(muted(terminalLabel).truncate()));
  }
}
