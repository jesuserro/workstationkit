import { View, div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { appHome, checking, exec, readTextFile, theme } from "herdr";

const modPath = "mods/wsk-synology-nas";
const core = @WSL_MACHINE@;
const corePath = @WSL_APP_ROOT@ + "/" + modPath;
const snapshotFields = [
  ["dsm", "DSM"], ["storage", "Disks"], ["raid", "RAID"], ["smart", "SMART"],
  ["temperature", "Temperature"], ["ram", "RAM"], ["swap", "Swap"], ["load", "Load"],
  ["network", "Network"], ["filesystem", "Filesystem"], ["capacity", "Capacity"], ["backup", "Backup"],
];

function button(id, label, action) {
  const t = theme();
  return div().id(id).px(8).py(5).rounded(4).bg(t.surface)
    .text_color(t.accent).cursor_pointer().on_click(action).child(label);
}

export default class Nas extends View {
  init(_, cx) {
    if (checking()) return;
    cx.spawn(async cx => {
      try {
        this.config = JSON.parse(await readTextFile(appHome() + "/" + modPath + "/local.json", { on: null }));
      } catch {
        this.config = null;
      }
      cx.notify();
    });
  }

  async request(kind, cx, work) {
    if (this.busy) return;
    this.busy = kind;
    cx.notify();
    try {
      await work();
    } finally {
      this.busy = null;
      cx.notify();
    }
  }

  checkTcp(cx) {
    return this.request("tcp", cx, async () => {
      this.tcp = null;
      try {
        const result = await exec("python3", [corePath + "/probe.py"], { on: core, timeout: 5000 });
        if (result.code !== 0) throw Error();
        this.tcp = JSON.parse(result.stdout);
      } catch {
        this.tcpError = "TCP check unavailable.";
      }
    });
  }

  browse(path, cx) {
    return this.request("smb", cx, async () => {
      this.path = path;
      this.listing = null;
      if (!path) return;
      try {
        const result = await exec("powershell.exe", [
          "-NoProfile", "-NonInteractive", "-File", appHome() + "/" + modPath + "/List-Nas.ps1",
          "-RelativePath", path,
        ], { on: null, timeout: 10000 });
        if (result.code !== 0) throw Error();
        this.listing = JSON.parse(result.stdout);
      } catch {
        this.listing = { ok: false, reason: "SMB listing unavailable." };
      }
    });
  }

  render() {
    const t = theme();
    const view = v_flex().size_full().min_h(0).text_color(t.foreground);
    const heading = label => div().font_semibold().child(label);
    const note = label => div().text_color(t.muted).child(label);
    view.child(heading(this.config?.label || "Synology NAS").px(12).py(7));
    if (!this.config) {
      return view.child(note(this.config === null ? "Private NAS configuration unavailable." : "Loading configuration…").px(12));
    }

    const snapshot = this.config.snapshot;
    if (/\bFAIL\b/i.test(snapshot?.filesystem ?? "")) {
      view.child(div().flex_none().px(12).py(6).bg(t.surface).text_color(t.ansi1).font_semibold()
        .child("RECOVERY HOLD · Recorded filesystem check failed"));
    }

    const sidebar = v_flex().w(228).flex_none().min_h(0).gap(4).p(10)
      .bg(t.chrome).overflow_y_scrollbar();
    sidebar.child(heading("Connectivity"));
    sidebar.child(button("nas-tcp", this.busy === "tcp" ? "Checking TCP…" : "Check TCP", (_, cx) => this.checkTcp(cx)));
    if (this.tcp) {
      for (const [name, open] of Object.entries(this.tcp.ports)) {
        sidebar.child(note(name + (open ? " · TCP reachable" : " · no TCP connection")));
      }
      sidebar.child(note(new Date(this.tcp.checkedAt).toLocaleString()));
    } else {
      sidebar.child(note(this.tcpError ?? "TCP status has not been checked."));
    }

    sidebar.child(heading("Recorded snapshot" + (snapshot?.date ? " · " + snapshot.date : "")).pt(6));
    for (const [field, label] of snapshotFields) {
      if (snapshot?.[field] != null) sidebar.child(note(label + ": " + snapshot[field]));
    }

    const shares = this.config.shares ?? [];
    sidebar.child(heading("Shares").pt(6));
    for (const [index, share] of shares.entries()) {
      sidebar.child(button("share-" + index, share.name, (_, cx) => this.browse(share.name, cx)));
    }

    const directory = v_flex().flex_1().min_w(0).min_h(0).gap(6).p(10).overflow_y_scrollbar();
    directory.child(heading("SMB directory listing · read only"));
    directory.child(note("For shell access, select the dedicated NAS tab in the native tab bar."));
    if (!this.path) {
      directory.child(note("Recorded share sizes · SMB access requires a Windows SMB session."));
      for (const [index, share] of shares.entries()) {
        directory.child(this.row(share.name, "Share", share.size ?? "—", "—",
          "root-share-" + index, (_, cx) => this.browse(share.name, cx)));
      }
    } else {
      const parent = this.path.split("/").slice(0, -1).join("/");
      directory.child(h_flex().gap(6)
        .child(button("nas-up", "Up", (_, cx) => this.browse(parent, cx)))
        .child(button("nas-list", "Refresh listing", (_, cx) => this.browse(this.path, cx))));
      directory.child(note(this.path).truncate());
      if (this.busy === "smb") directory.child(note("Listing one directory…"));
      else if (!this.listing?.ok) directory.child(note(this.listing?.reason ?? "SMB listing unavailable."));
      else {
        directory.child(this.row("Name", "Type", "Size", "Modified"));
        if (!this.listing.entries.length) directory.child(note("Empty directory."));
        for (const [index, entry] of this.listing.entries.entries()) {
          const type = entry.dir ? "Folder" : entry.link ? "Link" : "File";
          directory.child(this.row(entry.name, type, formatBytes(entry.bytes), entry.modified ?? "—",
            "directory-" + index, entry.dir ? (_, cx) => this.browse(this.path + "/" + entry.name, cx) : null));
        }
        if (this.listing.truncated) directory.child(note("First 500 entries only."));
      }
    }

    return view.child(h_flex().flex_1().min_h(0).min_w(0).child(sidebar).child(directory));
  }

  row(name, type, size, date, id, action) {
    const t = theme();
    const label = div().flex_1().min_w(0).truncate().child(name);
    if (action) label.id(id).cursor_pointer().text_color(t.accent).on_click(action);
    return h_flex().min_w(0).gap(6).items_center().py(3).text_size(12)
      .child(label)
      .child(div().w(40).truncate().child(type))
      .child(div().w(65).truncate().child(size))
      .child(div().w(108).truncate().child(date));
  }
}

function formatBytes(bytes) {
  if (bytes == null) return "—";
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 ** 2) return (bytes / 1024).toFixed(1) + " KiB";
  if (bytes < 1024 ** 3) return (bytes / 1024 ** 2).toFixed(1) + " MiB";
  return (bytes / 1024 ** 3).toFixed(1) + " GiB";
}
