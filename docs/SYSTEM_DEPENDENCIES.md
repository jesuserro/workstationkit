# System dependencies

Nix/Home Manager owns user-space tooling. The declarative host inventory under `system/packages/` is intentionally narrow:

- common bootstrap: Git, curl, Make, and Python 3;
- Ubuntu host primitive: Bubblewrap;
- WSL/host integrations: Docker Desktop, Azure CLI, and GitNexus where applicable.

Preview host actions before applying them:

```bash
make deps-check
make deps-actions
make bootstrap-os DRY_RUN=1
```

Do not add a host package when the same tool can be declared in `nix/modules/base.nix` or the locked development shell. A package belongs here only when it is required before Nix or crosses an OS/vendor boundary.
