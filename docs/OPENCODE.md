# OpenCode

The generated MCP configuration targets OpenCode v2 (`mcp.servers`, default enabled). Home Manager publishes the static `config/home/opencode.json` client configuration under `~/.config/opencode/`. PKC does not publish a separate global OpenCode `AGENTS.md`, skill catalog, or SOS command.

The MCP entries are generated from `ai/assets/mcps/MANIFEST.yaml` together with the Codex and Cursor artifacts:

```bash
make ai-mcp-governance
make ai-mcp-generate APPLY=1
```

The live home changes only after a human activates the selected Home Manager generation. Secrets are absent from the JSON file; launchers read sops-nix private files at runtime.

Project-specific MCP configuration remains owned by the project repository and may stack with this global workstation configuration.

## Go subscription: execution gate

OpenCode Go is provider `opencode-go`, endpoint
`https://opencode.ai/zen/go/v1`. Provider `opencode` is Zen PAYG and is outside
the authorized fallback. A model catalog or 100% quota reading proves neither
authentication for that harness nor a successful model response.

Home Manager publishes `pkc-opencode-go-smoke` from
[`scripts/opencode_go_smoke.py`](../scripts/opencode_go_smoke.py). Before human
activation, run the versioned script directly:

```bash
opencode --version
pi --version
quota-axi auth --provider opencode-go
quota-axi --provider opencode-go,codex,cursor --no-credential-refresh
python3 scripts/opencode_go_smoke.py --check
python3 scripts/opencode_go_smoke.py --harness opencode --model glm-5.3-flash --timeout 60
python3 scripts/opencode_go_smoke.py --harness pi --model glm-5.3-flash --timeout 60
python3 scripts/opencode_go_smoke.py --harness opencode --model glm-5.3 --timeout 60
python3 scripts/opencode_go_smoke.py --harness pi --model glm-5.3 --timeout 60
```

Run deliberately, once per candidate; there are no retries or automatic model
fallbacks. GLM-5.3 is the strong candidate; Flash is the quick connectivity
check. Kimi K3 is an explicit alternative (`--model kimi-k3`), requiring its own
PASS before selection. A short response tests connectivity, authentication and
latency, not sustained coding quality or FirstMate supervision.

The helper reads `OPENCODE_API_KEY` if already present; otherwise it reads an
existing API key from `${XDG_DATA_HOME:-~/.local/share}/opencode/auth.json`,
preferring `opencode-go` over the legacy `opencode` entry. It passes that key
only in the child environment, with both main and title model pinned to Go.
Reading a legacy entry is a candidate credential binding, not proof that the
key has a Go subscription: only inference can establish that. No login,
refresh, credential copy, session deletion, global export or store rewrite
occurs. Do not print the auth file or run `pi auth ... --credentials` in logs.

Each probe has its own HOME, XDG directories, Pi agent directory and empty Git
root under `--scratch-parent` (current directory by default). All disposable
state is removed. Global/project MCPs, external plugins and project instructions
are excluded; Pi tools are disabled and OpenCode permissions denied. Timeout
is 1–120 seconds (default 60), combined output is capped at 128 KiB, and the
helper reaps only its own process group. Only a fresh random exact response
and successful client exit produce `PASS`; OpenCode also needs a terminal
`step_finish` event. Raw vendor output is never printed.

The helper also enforces a local quota loop guard: every live attempt records
a sanitized per-(harness, model) marker (harness, model, epoch; never
credentials) under
`${XDG_STATE_HOME:-~/.local/state}/pkc/opencode-go-smoke/probes/` (one
small file per pair) before launching, and a second live probe of the same
harness+model within `--cooldown` seconds (default 60, `0` disables) is
refused with `probe_cooldown_active` before any subprocess or request is
launched — including after probing a different pair in between. The marker
write is best-effort and never fails the probe; `--check` neither records
nor consults the markers. Exit codes:

| Code / reason | Meaning / next action |
|---|---|
| 0 / `real_response_verified` | Real headless inference passed for this client/model only |
| 0 / `CREDENTIAL_AVAILABLE` | `--check` only; `execution_verified=false`, never an execution PASS |
| 2 / `credentials_not_configured` | No existing env/store key; stop for credential owner |
| 2 / `credential_store_unreadable` | Preserve the store; report to its owner |
| 2 / `client_not_installed`, `local_process_or_scratch_error` | Check installed package and writable scratch parent |
| 1 / `authentication_failed` | HTTP 401/unauthorized vendor output; no interactive retries |
| 1 / `access_forbidden` | HTTP 403/forbidden; credential may be valid but not entitled — stop for the subscription owner |
| 1 / `quota_or_rate_limit` | HTTP 429/rate limit; stop; consult native quota windows |
| 1 / `client_reported_timeout` | Client exited reporting its own deadline before the hard bound; not ready, do not loop |
| 2 / `probe_cooldown_active` | Same harness+model live probe already ran within `--cooldown`; no subprocess launched, no quota spent |
| 1 / `client_or_provider_error` | Failed client, malformed/incomplete stream or wrong response; not ready |
| 1 / `output_limit` | Client exceeded 128 KiB; no raw log dump |
| 124 / `timeout` | Hard bound expired; not ready, do not loop |

## Pi credential binding and FirstMate migration

Pi and OpenCode keep separate credential stores. With Pi 1.0.0,
`pi --list-models opencode-go` lists **available** models. In this checkpoint,
`pi auth check --provider opencode-go --no-refresh --json` returned
`credentials_not_configured`; updating the model catalog could not fix that.
The installed Pi catalog already included GLM-5.3 and Kimi K3. Passing the
existing key as `OPENCODE_API_KEY` in one isolated child made the Go models
available and enabled real inference without writing Pi auth.

The smoke helper's credential binding is ephemeral. It does **not** make a
normal Pi session or native FirstMate OpenCode launch authenticated. Before
migration, the credential owner must bind the existing key through the native
client's supported provider configuration (or an already approved scoped secret
environment). Never overwrite the other chat's authentication. No need to run
another login during diagnosis. Native readiness must be checked in the exact
launch environment, followed by another real response.

Update 2026-10-25: the credential owner bound the Go key in Pi's native store
(`opencode-go`, `api_key`, mode `600`); auth check reports `ready`. Persistence
levels, inventory and recovery gates: issue 324 runbook.

| Surface | Authority / acceptance |
|---|---|
| Packages and static config | Nix/Home Manager; build both profiles, human activation only |
| MCP config | `ai/assets/mcps/MANIFEST.yaml` + generator; never hand-edit `config/home/opencode.json` |
| API keys and auth sessions | Existing local owner; no Git, Chezmoi plaintext, new SOPS value or credential migration in this change |
| Go subscription/quota | OpenCode Console + quota-axi; model/window applicability and `early` uncertainty remain explicit |
| Worker dispatch | FirstMate native `crew-dispatch` + quota-array-dispatch; one worker/worktree |
| Primary and lifecycle | Existing visible Pi/FirstMate; no replacement, lock/PID mutation or hidden Herdr session |
| Live routing and roadmap resume | Director audit, native FirstMate Go launch acceptance, then authorized local change |
| Neon / Jesuserro.com production | Outside this task; no credentials, data, authorities or existing application PR changes |

The [dispatch example](examples/crew-dispatch.example.json) shows Codex then
Go/GLM-5.3 as an **opt-in migration target**, never live configuration. Arrays
are alternatives resolved by upstream quota-array-dispatch; order alone does
not promise strict Codex-first selection. FirstMate must deliberately prefer
Codex when feasible under the Captain's policy, then assess the proven Go
candidate. It must not infer an automatic quota handoff from this example.
Keep the current live configuration until the Director validates the native
launch, credentials, quota accounting and safe checkpoint/relaunch on the
pinned FirstMate version. Pi/Go is an optional candidate after the same gates.
Do not add Zen PAYG or Big Pickle as implicit alternatives.

Validation is offline: `make test-pkc` includes subprocess fixtures for success,
false success, stream errors, timeout, output limit, Go isolation and credential
preservation. Network smoke remains a separate explicit command; CI does not
receive personal keys. Evidence: 2026-10-24 checkpoint.

Official references: [Go](https://docs.opencode.ai/docs/go/),
[Pi provider setup](https://dev.opencode.ai/v2/docs/console/harnesses/pi/),
[OpenCode config precedence and enabled providers](https://opencode.ai/docs/config/).
