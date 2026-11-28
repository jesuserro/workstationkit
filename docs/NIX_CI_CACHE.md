# Nix CI cost and reproducibility

PR, push and manual CI validate the locked flake and both Home Manager profiles
when the workflow routes Nix-related changes. Push/root and dispatch always
validate both profiles. The read-only gate is:

```text
make nix-check
make home-build-all
make pkc-acpx-check
```

## Frozen binary packaging

`github:herdrdev/herdr-nix` supplies the official prebuilt Herdr release through
hash-verified fetches and Linux `autoPatchelfHook`. `flake.lock` owns the exact
revision. It avoids the Rust/Zig and `herdr-libghostty` source-build cost.
Herdr/PKC remains PIN-FROZEN; routine lock proposals do not advance it.
A Cachix hit is not evidence of full closure availability or anonymous source
access. Profile builds never activate a host.

## Runner hygiene

The workflow frees large unused runner components, reports disk use and bounds
Nix validation to 30 minutes. It retains no private run history in this guide.
The throttled Magic Nix Cache experiment (`flakehub-cache-action@v3.23.1`) was
rejected. No cache action, second cache owner or new orchestration is required.
Anonymous source retrieval and exact-root remote CI must be checked separately
from successful builds using an existing local Nix store.
