# Secrets and Age identity

The repository declares **which** secrets exist; it never ships their values.
The encrypted data is an operator-supplied local file that stays outside Git
(and outside any second repository). sops-nix publishes only the declared
runtime files.

| Item | Location | Owner |
|---|---|---|
| Declared names (single source of truth) | `secretNames` in `nix/modules/secrets.nix` | repository |
| Encrypted input (SOPS YAML) | `~/.config/workstation/secrets.sops.yaml` | operator, local |
| Age identity (private) | `~/.config/sops/age/keys.txt` | operator, local, never in Git |
| Runtime files | `~/.config/sops-nix/secrets/<name>` | sops-nix |

Declared secrets:

- `mcp/github_personal_access_token`
- `mcp/postgres_dsn`
- `mcp/minio_access_key`
- `mcp/minio_secret_key`
- `mcp/grafana_username`
- `mcp/grafana_password`
- `integrations/goodreads_api_key`

## Contract

- **Opt-in.** The module is inert unless `workstation.secrets.enable = true`. The
  real `home-wsl` and `office-wsl` profiles opt in because their MCP launchers
  expect these files.
- **Credential-free build.** Evaluating and building a profile never reads the
  encrypted input: the path is a string, not a Nix path literal, so ciphertext is
  not copied into the Nix store and `sops.validateSopsFiles` is off for it.
- **Fail closed.** At activation, before anything is written, the generation
  refuses to proceed if the input or the Age identity is missing or empty, or the
  input fails **structural** validation (`scripts/secrets_input_check.py`): one safe-parsed
  YAML mapping with no duplicate keys, anchors or aliases; only the declared groups; every
  declared leaf a well-shaped `ENC[AES256_GCM,data,iv,tag,type]` marker (base64 parts, IV 32
  and tag 16 bytes); a plausible `sops` block (MAC marker, Age recipients with armored
  stanzas); no plaintext, no undeclared non-empty leaf. An explicit empty string (`""`) is
  tolerated, as SOPS stores it. Diagnostics give line numbers and declared names, never a value.
  Nothing is disabled silently. To run a profile without secrets, set
  `workstation.secrets.enable = false` in a local module on purpose.
- **Structure is not cryptography.** The check does not decrypt, verify the MAC, or prove the
  Age identity can open the file. Only sops-nix with your identity does that, when activation
  starts the secrets service; a structurally valid file can still fail there.
- **Exact interpreter.** Activation runs the check with a Nix-pinned
  `python3.withPackages (ps: [ ps.pyyaml ])` from the locked nixpkgs (`-I`, no ambient `PATH`,
  no extra dependency). `make secrets-check-input` uses the dev shell's PyYAML (`nix develop`).
- **Other location.** Set `workstation.secrets.sopsFile = "/absolute/path.yaml";`
  (string, not `./path`) in a local module to use another file.
- **Unchanged consumers.** Runtime paths and secret names are identical to the
  previous layout, for example
  `~/.config/sops-nix/secrets/integrations/goodreads_api_key`.

## Provision (human, once per machine)

```bash
mkdir -p ~/.config/workstation ~/.config/sops/age
# 1. Your private Age identity (keep it local; back it up outside the repository):
age-keygen -o ~/.config/sops/age/keys.txt     # skip when you already have one
# 2. Recipient rules next to the encrypted file (template: .sops.yaml.example):
cp .sops.yaml.example ~/.config/workstation/.sops.yaml   # then put YOUR public recipient in it
# 3. Create the encrypted input; sops opens an editor, values never touch Git:
cd ~/.config/workstation && sops secrets.sops.yaml
```

The file structure (names nested by group; every value encrypted) is shown by the
synthetic, non-decryptable example `tests/fixtures/secrets/synthetic-input.yaml`.
It is a shape reference only; do not use it as a payload.

```bash
make secrets-check-input   # structure of ~/.config/workstation/secrets.sops.yaml
make secrets-check-ci      # repository declarations only; no input needed
make secrets-check         # also verifies the local Age identity is readable
```

Home Manager activation is human-only. Activating refuses (fail closed) until the
input and identity are in place; adding a declaration alone never publishes a
runtime file.

## Private working source

The private source checkout may still carry the legacy in-tree encrypted file;
when it exists the module keeps using it, so the live checkout is unchanged.
It is excluded from the public export (`make secrets-check-candidate ROOT=<tree>`
fails while it ships). Move to the local input with the explicit cutover in the
private v1.0.81 record before relying on a public checkout.

MCP launchers read private files at execution time. Do not generate a shared
environment file, echo values, or embed credentials into static client
configuration. GitHub CLI auth, agent sessions, and other mutable credential
stores remain owned by their runtime tools.
