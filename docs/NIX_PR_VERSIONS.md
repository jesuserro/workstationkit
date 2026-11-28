# Flake PR package forecast (earlier review)

The selected-input updater snapshots both `jesus@home-wsl` and
`jesus@office-wsl` before and after changing `flake.lock`. It replaces the
existing bot PR body through `create-pull-request`'s `body-path`; it never
posts comments, so successive runs update one body instead of duplicating
output. Temporary JSON snapshots and Markdown live in a unique runner
temporary directory and are removed at job end.

## What is compared

1. **Derivation closure (primary).** For each profile, the script evaluates
   `activationPackage.drvPath` and reads `nix derivation show --recursive`.
   That is the real, complete Nix derivation graph of the generation for
   BEFORE (base lock) and AFTER (candidate lock), including transitive
   dependencies. It is instantiated only: no build, no substitution, and
   the host is never activated. Rows are grouped by explicit `pname` and
   versions come only from explicit `version` metadata (plain env or
   structured attrs). The v4 JSON top-level `version` is the format number
   and is ignored. Derivations without `pname`/`version` (hooks, scripts,
   `python3-3.13.17-env`) are listed separately, with versions
   `NO_VERIFICADO`. Fixed-output derivations (sources, patches) are counted
   as `Sources ±`, not listed.
2. **Declared `config.home.packages`.** This is the earlier declared-package
   table. It is kept for the declared list.

A derivation closure is a **superset** of what activation installs: it also
contains compilers, bootstrap stages and fetchers.

## Runtime membership and the cost tradeoff

- The updater body has no build, so runtime membership is
  `NO_VERIFICADO` there.
- Dispatched `test.yml` (`nix-validate`) already builds both candidates
  with `make home-build-all`. Right after that build, it reuses the
  candidate generations. `nix-store --query --requisites` reads their
  runtime closures from the local store, which never builds or
  substitutes. It also re-instantiates the base derivation closure from a
  `git worktree` of the merge base. The rendered forecast gains an
  `AFTER runtime` column (`runtime: <versions>` or `build-only`). The
  forecast goes to that job's summary and the `nix-closure-forecast`
  artifact. `test.yml` stays `contents: read` and does not write to the PR.
- **The base runtime closure is never built.** Getting it would need a
  second Home Manager build per profile, which roughly doubles the most
  expensive CI step and runner disk use. So BEFORE runtime membership stays
  `NO_VERIFICADO` by design, and is not inferred.

## Reading the table

| Change | Meaning |
| --- | --- |
| `UPDATED` | Explicit version set differs (for example `0.164.0` → `0.167.1`). |
| `DERIVATION_CHANGED` | Same or unknown version, different derivation (rebuild, patch, dependency change). It does not prove different output bytes. |
| `ADDED` / `REMOVED` | Identity present only in AFTER / BEFORE. For unversioned names, a rename appears as one of each. |
| `UNCHANGED` | Identical derivation set, so the build is identical. |
| `NO_VERIFICADO` | Unknown: missing version metadata, a failed evaluation, or a missing runtime query. The reason is shown. A failed side never turns into bulk additions or removals. |

BEFORE/AFTER list every version of an identity found in the closure, in
natural order (for example `3.13.17, 3.14.8`). Rows that are identical for
both profiles are merged (`home-wsl, office-wsl`). Rows that differ stay
separate. Priority developer tools from earlier review appear first with all
statuses. A tool that is not found under an explicit `pname` is named
explicitly.

The PR body is kept under 60000 characters (GitHub's limit is 65536). Long
lists are truncated with a notice, and the untruncated report is uploaded
as the `nix-closure-forecast` artifact.

All of this predicts a future activation. It makes no claims about
installed packages, APT, WinGet or WSL. Package origin (stable/unstable)
remains `NO_VERIFICADO`. Executable `--version` output is not verified.

## Validation gates

The updater still requires `make nix-check`. The expensive candidate builds
run in PR, push and explicitly dispatched `test.yml`, which keeps
`make nix-check`, `make home-build-all` and `make pkc-acpx-check` at its
checked-out HEAD. No supplied flag or artifact can skip these checks. No
cache, orchestration, auto-merge or activation was added.

Focused checks:

```sh
nix develop --command python3 -m pytest tests/python/test_nix_pr_versions.py
git diff --check
```

The tests run offline. One of them instantiates a tiny fixture in a private
`local?root=` chroot store (no daemon, network or build) to check the real
`nix derivation show` format.
