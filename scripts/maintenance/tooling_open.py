#!/usr/bin/env python3
"""Read-only opener for the latest maintenance tooling.md report.

Single source of truth: the per-run Markdown written by manual Nix maintenance.
This command never re-probes inventory, never starts MCP servers, and never
syncs Markdown into the repository. Chrome cannot render Markdown natively, so
a disposable sanitized HTML sibling is derived in the same run directory.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import subprocess
import sys
from pathlib import Path

STATE_REL = Path("dotfiles") / "manual-maintenance"
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'none'"


def default_state_root() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg) / STATE_REL
    return Path.home() / ".local" / "state" / STATE_REL


def resolve_latest_tooling_md(state_root: Path) -> Path | None:
    """Prefer latest-tooling.tsv md=, then latest.tsv run=, else newest runs/*/tooling.md."""
    latest_tooling = state_root / "latest-tooling.tsv"
    if latest_tooling.is_file():
        for line in latest_tooling.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("md="):
                candidate = Path(line.partition("=")[2].strip())
                if candidate.name == "tooling.md" and candidate.is_file():
                    return candidate
    latest = state_root / "latest.tsv"
    if latest.is_file():
        run_path = ""
        for line in latest.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("run="):
                run_path = line.partition("=")[2].strip()
                break
        if run_path:
            candidate = Path(run_path) / "tooling.md"
            if candidate.is_file():
                return candidate
    runs = state_root / "runs"
    if not runs.is_dir():
        return None
    found: list[Path] = []
    for child in runs.iterdir():
        if child.is_dir():
            md = child / "tooling.md"
            if md.is_file():
                found.append(md)
    if not found:
        return None
    found.sort(key=lambda p: p.parent.name, reverse=True)
    return found[0]


def _split_table_row(line: str) -> list[str] | None:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return None
    cells = [c.strip() for c in stripped.strip("|").split("|")]
    return cells


def _is_separator_row(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-{3,}:?", c or "") for c in cells)


def _text(value: str) -> str:
    # Report Markdown already entity-escapes cells; normalise once, then escape
    # everything so no source text can become markup.
    return html.escape(html.unescape(value))


# Only these fixed tokens become classes/labels; source text never becomes HTML.
STATUS_STYLES = {
    "updated": ("✓", "UPDATED"), "pass": ("✓", "PASS"), "unchanged": ("=", "UNCHANGED"),
    "missing": ("!", "MISSING"), "error": ("×", "ERROR"),
    "hold": ("Ⅱ", "HOLD"), "unknown": ("?", "UNKNOWN"),
    "project-local": ("·", "PROJECT-LOCAL"),
    "devshell-only": ("·", "DEVSHELL-ONLY"), "optional": ("·", "OPTIONAL"),
}
ATTENTION = {"missing", "error", "hold", "unknown"}


def _row_status(header: list[str] | None, row: list[str]) -> tuple[int, str] | None:
    """Classify Status only; never infer a successful update from available versions.

    Failures and holds override the comparison prefix in composite WinGet status.
    Absent/malformed Status columns remain ordinary escaped table data.
    """
    status_header = "Run state" if header and "Run state" in header else "Status"
    if header is None or status_header not in header:
        return None
    index = header.index(status_header)
    if index >= len(row):
        return index, "unknown"
    value = html.unescape(row[index]).strip().lower()
    parts = value.split("; ")
    base = parts[0]
    if base in {"error", "failed", "fail"} or any(p.startswith("winget failed ") for p in parts[1:]):
        return index, "error"
    if base in {"hold", "held"} or any(p.startswith("winget held:") for p in parts[1:]):
        return index, "hold"
    if any(re.fullmatch(r"winget updated -> (?!unknown/not verified).+ \(verified\)", p) for p in parts[1:]):
        return index, "updated"
    if base == "missing":
        return index, "missing"
    if base == "availability changed":
        after_index = next((i for i, h in enumerate(header) if h in
                            {"Current (after)", "After", "Installed / observed after"}), None)
        if after_index is not None and after_index < len(row) and row[after_index] == "missing":
            return index, "missing"
        return index, "unknown"
    if base == "version changed":
        # The report producer classifies observed before/after version changes.
        return index, "updated"
    if base in {"updated", "unchanged", "project-local"}:
        return index, base
    if base == "verification improved":
        return index, "pass"
    if base == "pass":
        return index, "pass"
    if base in {"devshell-only", "optional"}:
        return index, base
    if base == "project-local only (no global install by policy)":
        return index, "project-local"
    return index, "unknown"


def markdown_to_safe_html(markdown: str, title: str = "tooling report") -> str:
    """Escape-first HTML from existing Markdown only (tables, headings, lists, paragraphs)."""
    body_parts: list[str] = []
    counts = dict.fromkeys(STATUS_STYLES, 0)
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        cells = _split_table_row(lines[i])
        if cells is not None:
            rows: list[list[str]] = [cells]
            i += 1
            while i < len(lines):
                next_cells = _split_table_row(lines[i])
                if next_cells is None:
                    break
                rows.append(next_cells)
                i += 1
            if len(rows) >= 2 and _is_separator_row(rows[1]):
                header, body = rows[0], rows[2:]
            else:
                header, body = None, rows
            body_parts.append('<div class="table-scroll" role="region" aria-label="Tooling table" tabindex="0"><table>')
            if header is not None:
                body_parts.append("<thead><tr>")
                body_parts.extend(f'<th scope="col">{_text(c)}</th>' for c in header)
                body_parts.append("</tr></thead>")
            body_parts.append("<tbody>")
            for row in body:
                classified = _row_status(header, row)
                if classified:
                    status_index, status = classified
                    counts[status] += 1
                    attention = "true" if status in ATTENTION else "false"
                    body_parts.append(f'<tr class="status-{status}" data-attention="{attention}">')
                else:
                    status_index, status = -1, "unknown"
                    body_parts.append("<tr>")
                for index, cell in enumerate(row):
                    badge = ""
                    if index == status_index:
                        icon, label = STATUS_STYLES[status]
                        badge = f'<strong class="badge"><span aria-hidden="true">{icon}</span> {label}</strong> '
                    content = _text(cell)
                    if re.fullmatch(r"https://github.com/jesuserro/workstationkit/pull/[0-9]+", cell):
                        content = f'<a href="{content}" rel="noreferrer">{content}</a>'
                    body_parts.append(f"<td>{badge}{content}</td>")
                body_parts.append("</tr>")
            body_parts.append("</tbody></table></div>")
            continue
        raw = lines[i]
        i += 1
        if not raw.strip():
            continue
        heading = re.match(r"^(#{1,3})\s+(.*)$", raw)
        if heading:
            # h1 is the page title; report headings start one level lower.
            level = len(heading.group(1)) + 1
            body_parts.append(f"<h{level}>{_text(heading.group(2))}</h{level}>")
            continue
        if raw.startswith("- "):
            body_parts.append(f"<ul><li>{_text(raw[2:])}</li></ul>")
            continue
        body_parts.append(f"<p>{_text(raw)}</p>")
    safe_title = html.escape(title)
    body = "\n".join(body_parts) if body_parts else "<p>(empty report)</p>"
    summary = '<ul class="summary" aria-label="Tool status counts">' + "".join(
        f"<li>{label}: {counts[key]}</li>" for key, (_, label) in STATUS_STYLES.items()
    ) + "</ul>"
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        # quote=False: CSP uses single quotes; attribute is double-quoted.
        f'<meta http-equiv="Content-Security-Policy" content="{html.escape(CSP, quote=False)}">\n'
        f"<title>{safe_title}</title>\n"
        "<style>\n"
        "body{font-family:system-ui,sans-serif;margin:1.5rem;background:var(--bg);color:var(--fg)}\n"
        ":root{color-scheme:light dark;--bg:#fafafa;--fg:#171717;--head:#e5e7eb;"
        "--line:#767676;--green:#166534;--green-bg:#eefbf1;--amber:#854d0e;--amber-bg:#fff8e6;"
        "--red:#991b1b;--red-bg:#fff1f2;--muted:#52525b;--grey-bg:#f1f1f3}\n"
        "@media(prefers-color-scheme:dark){:root{--bg:#111827;--fg:#f3f4f6;--head:#283548;"
        "--line:#9ca3af;--green:#86efac;--green-bg:#142c22;--amber:#fde68a;--amber-bg:#302817;"
        "--red:#fca5a5;--red-bg:#341c25;--muted:#c4c4ce;--grey-bg:#242936}}\n"
        ".table-scroll{overflow:auto;max-height:70vh;margin:.6rem 0}"
        "table{border-collapse:separate;border-spacing:0;width:100%;font-size:.875rem}\n"
        "th,td{border-bottom:1px solid var(--line);padding:.5rem;text-align:left;"
        "vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere}\n"
        "th{position:sticky;top:0;z-index:1;background:var(--head)}\n"
        "tr{--accent:var(--line);--tint:var(--bg)}td{background:var(--tint)}"
        "tr td:first-child{border-left:4px solid var(--accent)}"
        ".badge{color:var(--accent);display:inline-block}\n"
        ".status-updated,.status-pass{--accent:var(--green);--tint:var(--green-bg)}"
        ".status-missing,.status-hold{--accent:var(--amber);--tint:var(--amber-bg)}"
        ".status-error{--accent:var(--red);--tint:var(--red-bg)}"
        ".status-unknown,.status-project-local,.status-devshell-only,.status-optional{--accent:var(--muted);--tint:var(--grey-bg)}"
        ".status-unchanged{--accent:var(--muted)}\n"
        ".summary{display:flex;flex-wrap:wrap;gap:.4rem 1rem;list-style:none;padding:0}"
        "#attention-only:checked~.report tr[data-attention=false]{display:none}"
        ":focus-visible{outline:3px solid var(--fg);outline-offset:3px}"
        "p{white-space:pre-wrap;overflow-wrap:anywhere}"
        "ul{margin:.2rem 0;padding-left:1.2rem}h2,h3,h4{margin:1.2rem 0 .4rem}"
        "@media(max-width:600px){body{margin:.6rem}th,td{padding:.4rem}"
        "h1{font-size:1.4rem}.table-scroll{max-height:65vh}}\n"
        "</style>\n"
        "</head>\n"
        f"<body>\n<h1>{safe_title}</h1>\n{summary}\n"
        '<input type="checkbox" id="attention-only"> '
        '<label for="attention-only">Attention only (missing, error, hold, unknown)</label>\n'
        f'<main class="report">{body}</main>\n</body>\n</html>\n'
    )


def write_html_sibling(md_path: Path) -> Path:
    html_path = md_path.with_name("tooling.html")
    content = markdown_to_safe_html(
        md_path.read_text(encoding="utf-8"),
        title=f"tooling.md ({md_path.parent.name})",
    )
    html_path.write_text(content, encoding="utf-8")
    return html_path


def path_to_file_url(path: Path) -> str:
    """Build a file:// URL usable by Windows Chrome for WSL or native paths."""
    resolved = path.resolve()
    if sys.platform == "win32":
        return resolved.as_uri()
    if command_exists("wslpath"):
        try:
            win = subprocess.check_output(
                ["wslpath", "-w", str(resolved)],
                text=True,
                timeout=5,
                stderr=subprocess.DEVNULL,
            ).strip()
            if win:
                return windows_path_to_file_url(win)
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            pass
    return resolved.as_uri()


def windows_path_to_file_url(win_path: str) -> str:
    normalized = win_path.replace("\\", "/")
    if normalized.startswith("//"):
        # UNC e.g. //wsl$/Ubuntu/home/... → file://wsl$/Ubuntu/home/...
        return "file:" + normalized
    if re.match(r"^[A-Za-z]:/", normalized):
        return "file:///" + normalized
    return "file:///" + normalized.lstrip("/")


def command_exists(name: str) -> bool:
    from shutil import which

    return which(name) is not None


def find_chrome_exe() -> str | None:
    candidates = [
        "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe",
        "/mnt/c/Program Files (x86)/Google/Chrome/Application/chrome.exe",
    ]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(str(Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    for path in candidates:
        if Path(path).is_file():
            return path
    if command_exists("powershell.exe"):
        return "powershell-start"
    return None


def open_in_chrome(file_url: str) -> tuple[bool, str]:
    chrome = find_chrome_exe()
    if chrome is None:
        return False, "Chrome not found; HTML written for manual open"
    try:
        if chrome == "powershell-start":
            subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    f"Start-Process 'chrome' '{file_url}'",
                ],
                check=False,
                timeout=20,
                capture_output=True,
            )
        else:
            subprocess.run([chrome, file_url], check=False, timeout=20, capture_output=True)
        return True, "opened in Chrome"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Chrome launch failed: {exc}"


def is_wsl_or_windows() -> bool:
    if sys.platform == "win32":
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=None,
        help="Override manual-maintenance state root (tests).",
    )
    parser.add_argument(
        "--md",
        type=Path,
        default=None,
        help="Render this tooling.md instead of resolving the latest run.",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Only resolve/write HTML; do not launch Chrome.",
    )
    parser.add_argument(
        "--print-url",
        action="store_true",
        help="Print the file:// URL after writing HTML.",
    )
    args = parser.parse_args(argv)
    state_root = args.state_dir or default_state_root()
    if args.md is not None and not args.md.is_file():
        print(f"tooling=missing ({args.md} not found)", file=sys.stderr)
        return 1
    md = args.md or resolve_latest_tooling_md(state_root)
    if md is None:
        print("tooling=never-run (no existing tooling.md under manual-maintenance runs)")
        print("hint=run make maintenance-run first; make tooling-open only opens an existing report")
        return 0
    html_path = write_html_sibling(md)
    file_url = path_to_file_url(html_path)
    print(f"TOOLING_MD={md}")
    print(f"TOOLING_HTML={html_path}")
    if args.print_url or not args.no_open:
        print(f"TOOLING_URL={file_url}")
    print("hint=make tooling-open  # read-only; no inventory/MCP re-probe")
    if args.no_open:
        return 0
    if not is_wsl_or_windows():
        print("open=skipped (non-Windows host; open TOOLING_HTML locally)")
        return 0
    ok, detail = open_in_chrome(file_url)
    print(f"open={'ok' if ok else 'skipped'} ({detail})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
