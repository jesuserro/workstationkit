# Tooling inventory: run changes and upstream freshness

`tooling.md` and its derived `tooling.html` retain the observed Before / Current,
Available and Status columns and existing change colours. **UNCHANGED means no
observed change during this maintenance run; it does not mean latest.** The
separate pin-owned freshness table compares the observed installation, the
committed Git HEAD pin, and official upstream release evidence. It does not
update tools, change pins, activate Home Manager or modify historical reports.

Currently supported upstream checks are deliberately limited to Ruff, ty and
uv, whose approved versions are read from `HEAD:nix/pkgs/astral-binaries.nix`.
Dirty working-copy pins are not approval. Other tools retain their existing
package-manager evidence; absence of an offered update proves no upstream claim.

- **UP TO DATE:** installed version and approved pin both equal a successfully
  checked upstream stable version, checked less than six hours ago.
- **UPDATE AVAILABLE:** a successfully checked stable upstream version exceeds
  the installed version or approved pin. Review a pin PR before activation.
- **HOLD:** an explicit reason was supplied with evidence; pin ownership alone
  never implies a hold. Offline/stale evidence remains visible alongside a hold.
- **UNVERIFIED:** missing/failed/stale/offline evidence, failed local observation,
  unknown pin, or incomparable/regressed upstream version.

The report records its evaluation time, last successful UTC check, age in
seconds, last attempted UTC check, source, and failure/hold note. It is a frozen snapshot, not a live status.
A failed refresh keeps the last successful version and check timestamp but
cannot claim UP TO DATE or UPDATE AVAILABLE. The existing Status colours still
represent run changes; they do not represent freshness.

## Operation

The `versions_inventory.py report` CLI performs read-only GitHub release checks
for supported tools present in the saved after-inventory. No release assets or
installers run. At most three requests run concurrently: curl has a two-second
connect deadline, three-second total deadline and 1 MiB response limit; Python
adds a four-second subprocess deadline. No retries or auth-store reads occur.
Missing curl, timeouts, rate limits and malformed responses become UNVERIFIED.
The JSON comparison output remains backward compatible and does not make checks.
Direct Python Markdown rendering is also network-free.

The atomic cache defaults to
`${XDG_CACHE_HOME:-~/.cache}/dotfiles/tooling-upstream.json`. Successful checks
are reused for six hours; failed attempts have a fifteen-minute retry cooldown.
Cache write failures are reported without failing maintenance. Override with
`--freshness-cache PATH`. `--offline` makes no requests or cache writes and
labels cached evidence UNVERIFIED. Existing `~/.local/state` reports are untouched.

`--freshness-evidence PATH` renders an explicit evidence snapshot without requests
or cache writes, useful for reproducible temporary-state demonstrations:

```json
{
  "evaluated_at": "2026-11-21T10:00:00+00:00",
  "pins": {"ruff": "0.17.5", "ty": "0.0.105"},
  "tools": {
    "ruff": {
      "latest": "0.17.6",
      "checked_at": "2026-11-21T10:00:00+00:00",
      "source": "https://api.github.com/repos/astral-sh/ruff/releases/latest",
      "pr": "the previous internal review"
    }
  }
}
```

PR URLs and `hold` reasons are optional, explicitly supplied evidence. The
collector does not guess PR associations or embed a permanent PR number. Missing
PR evidence says `not observed`. Only exact Dotfiles GitHub pull URLs become HTML
links; other text remains escaped. Supplied evidence describes its stated
evaluation time and should be dated honestly; it is not a fresh network check.

## Validation and index coverage

The focused fixtures in `tests/python/test_tooling_report.py` cover unchanged
Ruff 0.17.5 with Git pin 0.17.5 and upstream 0.17.6, check timestamps, known PR
links, installed/pin mismatch, stale/offline failures, explicit holds, caching,
retry cooldown, bad responses and committed versus dirty pins. Tests use no
internet. Existing inventory/report/opener tests preserve output compatibility.

At implementation, the canonical GitNexus index was 20 commits stale and did
not contain the report/HTML functions: impact is **UNKNOWN**, not low risk.
Indexed CLI entry points had only inventory-local callers. Read-only impact and
changed-scope checks plus focused tests substitute for missing coverage; no
index refresh is part of this task.

Read-only detect-changes reported three touched tracked files with no indexed
symbol overlap; the new helper and tests are also unindexed. This is incomplete
coverage, not a clean-tree or safety claim. Focused tests own this surface.
