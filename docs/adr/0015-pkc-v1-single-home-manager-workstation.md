# ADR 0015: PKC v1 single Home Manager workstation

**Date:** 2026-10-04
**Status:** Accepted
**Author:** Jesús / Codex

## Context

The workstation had reached reproducible Nix/Home Manager coverage while still carrying parallel historical owners: Chezmoi publication, global mise, broad update wrappers, DevX integration, generated command adapters, and a physical repository tree snapshot. Their replacements were proven, so keeping them as fallbacks made ownership ambiguous and allowed configuration drift.

## Decision

Nix flakes and Home Manager are the sole owner of Linux user-space workstation state. The home and office profiles compose the same shared modules and `flake.lock`.

Home Manager publishes packages, shell/editor/Git settings, AI client configuration, retained prompts/rules, PKC personal policy only where the harness explicitly supports it, launchers, and sops-nix secret files. The retired shared skill catalog, per-client legacy `AGENTS.md` copies, and SOS command are not published. The Age identity, authentication stores, caches, sessions, FirstMate state, Treehouse leases, and other mutable runtime state remain local and unmanaged.

The following active layers are removed:

- Chezmoi templates, hooks, wrappers, and contracts;
- global mise and its locks/installers, plus the retired Aqua path;
- Linux Oh My Zsh and Powerlevel10k residues;
- duplicate curl/npm/APT installers for Nix-owned tools;
- broad update/apply wrappers and old command materializers;
- residual workstation DevX/DIL bootstrap and configuration;
- generated `STRUCTURE.md`, treegen, and their hook/test contract;
- tests and operational docs whose only subject was a retired surface.

The host boundary remains intentionally explicit: installing Nix, minimal Ubuntu/WSL prerequisites, Windows/WinGet, Docker Desktop, Azure CLI, and GitNexus. The GitNexus exception remains because nixpkgs has no suitable package.

Both profiles must evaluate and build without activation. A physical Home Manager activation is a human mutation gate. A future mini-PC is modeled as another thin host module; no physical mini-PC validation is claimed.

## Consequences

- There is one declarative user-space owner and no compatibility stack.
- Clone → Nix → local Age identity → selected Home Manager build → human activation → login is the canonical bootstrap.
- Static MCP configs contain no secrets; launchers read sops-nix private files.
- Tests move toward pytest ownership contracts while retaining Bats for real shell/WSL/Windows behavior.
- Historical ADRs remain readable but are explicitly superseded.

Rollback means reverting this decision and its removal commit as one reviewed change. Recreating isolated legacy fragments is not a supported rollback.

## Evidence

- `nix flake check --no-build`
- `make test-pkc`
- `make test-bats-ci`
- `make agent-validate-changed`
- `make workstation-check`
- `make ai-mcp-governance`
- `make secrets-check-ci`

## Deferred follow-up

The AXI packages currently use generated npm lockfiles through the repository's existing Nix helper. Upstream projects also publish pnpm locks. Migrating to `fetchPnpmDeps`/`pnpmConfigHook` may be more standard, but it requires multi-package packaging research and is intentionally deferred beyond the v1 cutover.
