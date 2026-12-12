# Agent workflow

1. Read `AGENTS.md` and the relevant project or workflow documentation.
2. Inspect the current tree and use GitNexus for unfamiliar flows.
3. Run impact analysis before changing a symbol; warn on HIGH or CRITICAL risk.
4. Make the smallest coherent change under the repository's ownership model.
5. Prefer pytest for deterministic contracts and Bats for real shell/WSL behavior.
6. Follow [GitHub-first validation](../CONTRIBUTING.md). Run focused checks,
   `make agent-validate-changed`, and `git diff --check`.
7. Run GitNexus changed-scope detection before committing.
8. Deliver through the repository's governed PR pipeline.

Home Manager owns user-space publication. Do not add another materializer or compatibility copy. Do not activate the live home automatically. Mutable auth, caches, sessions, and orchestration state remain local.
