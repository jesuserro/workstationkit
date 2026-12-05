# WSL tooling ownership and reports

Nix/Home Manager remains the single owner of user CLI packages. This change
adds Mike Farah `yq` (`pkgs."yq-go"`, not Python `pkgs.yq`), Taplo, Cloudflare
Tunnel (`cloudflared`), GitHub Actions `act`, the official npm `neon` CLI,
and the official native Vercel CLI.
It does not activate a profile. `devxkit` is a project operational CLI, not a
global package manager; these tooling additions introduce no DevXKit installer
or updater.

Cursor Agent remains vendor-owned at `~/.local/bin/agent` and
`~/.local/bin/cursor-agent`. Inventory runs only those explicit executables
with `--version`; it never reinstalls or self-updates them. Claude, Codex,
OpenCode (including Go provider use), and gh keep their existing Nix owners.
Provider/model selections are not CLI versions and are not queried.

Cloudflare [recommends project-local Wrangler](https://developers.cloudflare.com/workers/wrangler/install-and-update/).
Use a project's reviewed lockfile and existing local executable; this report
never runs npx to obtain it. Existing `/usr/bin/pnpm` is reported with its
observed owner; this change does not introduce a second pnpm owner. Docker
Desktop and Windows host tooling retain their existing boundaries. Azure is
not added to either Home Manager profile.

## Pinned npm packaging and constraints

The [Neon CLI](https://neon.com/docs/reference/neon-cli) is npm package `neon`,
executable `neon`; `neonctl` is a legacy alias, probed separately when present.
`pkgs.neon` is an unrelated WebDAV library and is never used here.
`nix/pkgs/neon-cli.nix` follows the existing `buildNpmPackage` pattern:
fixed tarball hash, vendored runtime manifest and lockfile, fixed dependency
hash, prebuilt upstream `dist/`, disabled lifecycle/build/pack scripts, pinned
Node wrapper, and a sandboxed installed-executable version check. The vendored
manifest is upstream's published manifest with only `devDependencies` removed;
these include unpublished monorepo workspace packages irrelevant to the
published executable. Optional runtime dependencies remain in the lock.

[Vercel's native Linux x64 package](https://www.npmjs.com/package/@vercel/vc-native-linux-x64)
is pinned in `nix/pkgs/vercel-native.nix` at `65.14.0` with its tarball
SHA-256, extracted from the vendor's official `@vercel/vc-native-linux-x64`
package. Unlike npm `vercel@65.14.0` (whose launcher depends on unavailable
`@vercel-internals/cli-core@65.14.0`), this artifact is self-contained and
ships the actual compiled `vercel` executable. The Nix derivation uses
`autoPatchelfHook` and `dontStrip` (the binary crashes if stripped), and was
verified by `vercel --version` returning `65.14.0`. Neither a global npm
install nor a runtime installer is used. Linux x64 is the supported profile;
Windows CLI remains Windows-owned.

## Observed before/after versions

Use the existing inventory snapshot store (XDG state by default):

```sh
make versions-snapshot VERSIONS_ARGS='--skip-windows --state-dir /tmp/tooling-baseline'
# Perform only separately authorized maintenance, then inspect:
make versions-diff VERSIONS_ARGS='--skip-windows --state-dir /tmp/tooling-baseline'
```

`versions-diff` retains its existing change list and adds a complete terminal
table: category, tool, owner, before, after, status. Every tracked entry is
included, even unchanged/missing/unknown tools. Snapshot membership additions
and removals mean “tracked”, not “installed/uninstalled”. Missing probes and
failed/empty/unknown versions never become “updated”. A missing baseline is
explicitly “no baseline”. Owner/path changes are provenance changes.

For a full Markdown table without running any probes, compare two existing
inventory JSON files (plain inventory or snapshot `--json` wrapper):

```sh
make versions-report VERSIONS_ARGS='--before before.json --after after.json'
# Optional --json returns the same six-column rows as structured data.
```

`inventory --json` emits the current observation without writing a snapshot.
`report` only reads the supplied files. Storage and schema remain the existing
inventory/snapshot format; no competing update or state framework is added.
The Nix-owned Python already supplies PyYAML for the committed MCP manifest.

The explicitly invoked `make maintenance-run` captures a read-only
workstation inventory **before APT** and after the full seven-stage maintenance
(Windows, WSL, Home Manager and WinGet evidence). The last stage writes a
single `tooling.md` with per-tool before, after, known available version,
owner/provenance and verification status, grouped by development domain.
Unknown and missing baseline observations are never presented as updates.

Runtime health now stores sanitized before/after JSON and shows a separate
per-runtime table (version, auth, execution, renewal, gate and status).
A manual maintenance run authorizes bounded native Vercel/Neon renewal;
ordinary diagnostics remain read-only. Expected UNKNOWN (no model test,
unverified remote tunnel) is informational; a HOLD, timeout, malformed
evidence or other actionable cause emits a specific warning. Renewal is not
a package version update. See [runtime health](AGENT_RUNTIME_HEALTH.md).

The Markdown is the **single source of truth** for the run. Its disposable,
sanitized `tooling.html` sibling is linked using an absolute OSC 8 hyperlink
in compatible Windows Terminal sessions (Ctrl+click), with plain file URL and
`make tooling-open` as fallbacks. The latter only renders the existing
Markdown and opens Chrome when explicitly requested; maintenance never opens
Chrome or starts MCP. Detailed package logs remain in their phase directories;
the terminal defaults to compact status output, with
`MAINTENANCE_FULL_OUTPUT=1` for full streaming. Reporting failure is a warning,
not a fabricated version transition. Status/dry-run do not update anything.

The Python focus group also tracks pyright separately from ty and ruff.
Pyright is owned by the Nix development shell and CI, **not** installed
on the global Home Manager PATH; absence there is labelled DEVSHELL-ONLY,
not an error or an upstream update.

The separate **HOME Desktop Commander (local)** focus group tracks two runtime
components (not generic MCP launchers):

- **Desktop Commander**: read the version from the installed release's
  package.json and require the configured entrypoint to exist.
- **OpenAI Tunnel Client**: run only the installed pinned binary's
  --version command and verify version + Git SHA against pins.json.

Both rows require an active home-mcp-tunnel.service whose ExecStart
references the **exact installed release paths** before claiming an active
version. When the service is inactive, unverified or pointing elsewhere,
the report says UNKNOWN, even if a release folder exists. The probe never
starts DC, opens a tunnel, reads runtime.env, retrieves credentials, sends
network requests, or includes raw service command/environment payloads in
the report. Pin versions alone are not treated as verified running versions.
Adding new tracked tools to a historical snapshot does not invent a past
upgrade: without an observed baseline, status remains NO BASELINE.

MCP rows enumerate **all** entries in committed
`ai/assets/mcps/MANIFEST.yaml`, with the declared launcher runtime as provenance.
They do not prove installation/readiness: server versions are explicitly
unknown. The inventory never runs MCP launchers, reads runtime client config,
examines environment/argument payloads, or reads auth/token stores. Executable
version probes and declared launcher entries are distinct observations.

**GitNexus** and **Serena** remain optional knowledge MCPs declared in the
manifest (Codex/Cursor/OpenCode). They are complementary: GitNexus owns graph
structure and impact; Serena owns LSP symbol navigation where configured.
Maintenance and `make tooling-open` must not start or reconfigure them. Active
Codex sessions that already run those MCP servers stay untouched under the
PIN-FROZEN agent policy.

A sanitized full example from this worktree is in
the previous internal record.
Observed versions are separate from evaluated candidate package versions:
building a generation does not install it or change the active workstation.

## Own-project releases and tags

```sh
make project-versions
make project-versions VERSIONS_ARGS='--json'
make project-versions VERSIONS_ARGS='--repo devxkit --repo obsigen'
```

Defaults are `jesuserro/{workstationkit,devxkit,obsigen}` (public projects only),
as declared by `scripts/project_versions.py`. Requests
use existing gh authentication with prompts disabled, explicit github.com,
GET-only REST calls and a ten-second subprocess timeout per request (hard
maximum twenty seconds). No auth/login writes or stderr/secret payloads are
printed. No unbounded `--all` sweep is supplied; repeat `--repo` for at most
twenty own repository names.

The primary source is `/repos/jesuserro/NAME/releases/latest`: GitHub's latest
published, non-draft, non-prerelease release, with its publication timestamp
and URL. Only a 404 triggers tag fallback; auth, timeout, malformed response
and rate-limit failures remain unknown. A 404 can also mean an inaccessible
repository and is not proof that a project has never released.

Fallback reads `/tags?per_page=10`, then commit metadata for those tags. It
selects the newest **commit committer date within that bounded API window**,
not the greatest semantic version or a fabricated tag creation date. The
status states the bound and that creation date is unknown; older-commit tags
created recently or tags outside this window can be missed. This limit keeps
the five-project default to at most sixty GETs (normally far fewer). Missing
tag dates prevent a ranking claim. Output distinguishes release/tag/unknown
and includes the GitHub provenance URL.

## HTML status presentation (v1.0.44)

`tooling-open` derives HTML exclusively from the saved `tooling.md`; it does not
probe newer versions. Tables with a `Status` column get fixed labels and row
borders/tints: version changed/updated → green UPDATED; unchanged → neutral
UNCHANGED; missing → amber MISSING; failed/error (including WinGet failure) →
red ERROR; hold/held (including WinGet hold) → amber HOLD; unrecognized or unknown
→ muted UNKNOWN; project-local → grey PROJECT-LOCAL. Failures and holds take
precedence over the comparison prefix. An available candidate alone never
means UPDATED. Scoped policy absences have separate grey DEVSHELL-ONLY and
OPTIONAL labels. Original status text remains visible beside each label.

Counters count rows in Status tables only, excluding duplicated WinGet evidence
and event tables. The optional attention checkbox hides classified rows outside
MISSING/ERROR/HOLD/UNKNOWN using CSS only; other evidence stays visible. The
script-blocking CSP is unchanged, and no network assets or JavaScript are used.
Headers stick inside keyboard-focusable scrolling tables; small screens can
scroll horizontally. Text labels complement color, with light/dark text colors
covered by contrast tests. Browser/assistive-technology host review is still a
Director postflight when not available in the implementation environment.

Global absence is not proof of a missing owned installation: pytest belongs to
the repository `nix develop` devShell, GitNexus is an optional externally pinned
runtime, the retired Neon alias `neonctl` is optional (the managed CLI is
`neon`), and Wrangler belongs to consumer projects. Inventory marks only their
absent global executables as `devshell-only`, `optional`, or `project-local`;
it does not claim those scoped installations were verified. If a present
executable fails a probe, its version stays unknown. Other missing tools retain
missing status. A transition into a devShell is a scope change, not evidence of
an update. `lock-owned (flake PR)` describes standard Home Manager ownership, never
upstream latest. Astral's `ruff`, `ty` and `uv` are separately pinned in
`nix/pkgs/astral-binaries.nix`; their availability label is now
`release-pin owned (Astral PR)`. A Tuesday/Friday GitHub workflow proposes
updates from official GitHub Release SHA-256 digests and validates them in a
reviewable PR. `make maintenance-run` activates only an approved `main` and
never downloads a newer Astral candidate opportunistically.

In compact terminal mode, WinGet now emits a sanitized, bounded package
progress record containing the planned application, package ID and its
before/target version. The maintenance wrapper displays it at the start of
each planned package and in subsequent heartbeat lines, while raw installer
messages remain in per-package logs. If WinGet has no reliable plan metadata,
normal generic heartbeats remain. A version shown while RUNNING is a candidate,
not evidence of installation; only final verified evidence reports UPDATED.

## PowerShell 7.7 MSIX migration (2026-11-18)

The HOME Windows user migrated from PowerShell 7.6.10 MSI to 7.7.0 MSIX via
WinGet, then uninstalled the MSI from Windows Apps. The registered MSIX and
WindowsApps execution alias were verified; the previous Program Files
PowerShell/7 directory is absent.

Inventory now prefers the registered Microsoft.PowerShell MSIX version over any
stale 7.6 MSI uninstall entry, while keeping the registry fallback for MSI-only
hosts. The legacy MSI-to-MSIX HOLD remains as a protective compatibility guard
for *unmigrated* hosts; it no longer matches the installed 7.7 MSIX.

This change does not modify Windows Terminal, PATH, packages, or PowerShell
profiles. Historical maintenance reports remain immutable. A fresh inventory
run is required to show the migrated version in the next tooling report.

For the Windows tunnel prerequisites, the same Windows inventory probes
`node.exe`, `npm.cmd` and `rg.exe` on its process PATH. Failed version
probes show as unknown and unresolved commands show as missing. The existing
WinGet report includes installed Node.js LTS and ripgrep MSVC package rows when
observed. These rows describe host tooling. Scheduled-task health and explicit
shell selection are checked separately in the [Windows tunnel runbook](runbooks/home-mcp-tunnel-windows.md).

## Pin-owned upstream freshness (v1.0.59)

The existing `tooling.md` and its disposable `tooling.html` view share one
freshness section for Ruff, ty, uv, Neon, Vercel, Cloudflare CLI (`cf`),
cloudflared and HOME Desktop Commander. No extra dashboard or installer.
The collector reuses `scripts/upstream_pins.py` registry/release validators
through a bounded curl transport (2-second connect, 3-second total, 1 MiB,
three concurrent requests). Successful checks expire after six hours; failure
retries wait fifteen minutes. Offline mode performs no requests or cache writes.

Pins come from committed HEAD owner files, never dirty working-tree intent.
`UP TO DATE` requires recent valid upstream evidence, a confirmed observed
version and an equal committed pin. `UPDATE AVAILABLE` requires confirmed
versions with upstream ahead of the pin or actual runtime. Unknown observations,
network failures, expired evidence and unsupported release formats are
`UNVERIFIED`; old upstream versions remain labelled with their check date.
Identical aliases/observations collapse into one row; conflicting observations
cannot establish freshness. Windows/MCP launcher rows are excluded.

Explicit `# freshness-hold: <candidate> <reason>` comments in the existing Nix
pin owner record reviewed decisions, separate from cached network evidence.
Neon 9.9.10 is approved after the isolated Nix build and authenticated organization read
([evidence](NEON.md)). The single report includes Neon readiness. Cloudflare `cf` remains HOLD for manual
release-candidate review, including if a future stable release appears. Remove
or update a HOLD only after an explicit reviewed acceptance decision. HOLD
can coexist with unavailable network evidence; it never certifies latest.

Desktop Commander's committed pin is a staged candidate. Inventory reads the
installed candidate manifest and separately checks the release path referenced
by the active user unit against that release's local manifest/entrypoint.
This reports candidate 0.3.4 versus active 0.3.3 without claiming activation.
An unavailable/unmatched unit remains UNVERIFIED. It never reads runtime.env,
launches MCP servers, restarts the service or checks authenticated production APIs.
