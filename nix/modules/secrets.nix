{ config, lib, pkgs, ... }:

# Local encrypted-input interface for sops-nix (WorkstationKit v1.0.81).
#
# The repository declares WHICH secrets exist (names only). The encrypted data
# is operator-supplied and stays outside Git:
#
#   default file:  ~/.config/workstation/secrets.sops.yaml  (a string, never
#                  copied into the Nix store, never read at evaluation time)
#   Age identity:  ~/.config/sops/age/keys.txt             (machine-local)
#   runtime files: ~/.config/sops-nix/secrets/<name>       (unchanged paths)
#
# The profiles opt in with `workstation.secrets.enable = true`. When enabled,
# activation fails closed (before any file is written) if the local encrypted
# input or Age identity is missing or structurally invalid; nothing is skipped
# silently. Builds never need credentials. Set `enable = false` explicitly in a
# local module to run a profile without secrets. Contract and synthetic example:
# docs/SECRETS_EXAMPLES.md, tests/python/test_secrets_input.py.
let
  cfg = config.workstation.secrets;

  # Names only (the single source of truth); scripts/secrets-check.sh reads this list.
  secretNames = [
    "integrations/goodreads_api_key"
    "mcp/github_personal_access_token"
    "mcp/postgres_dsn"
    "mcp/minio_access_key"
    "mcp/minio_secret_key"
    "mcp/grafana_username"
    "mcp/grafana_password"
  ];

  # Private working source only: the legacy in-tree encrypted file keeps the
  # live checkout byte-for-byte compatible. It is excluded from the public
  # export, where the default becomes the local file below.
  legacyRepoFile = ../../secrets.sops.yaml;
  legacyPresent = builtins.pathExists legacyRepoFile;
  localFile = "${config.xdg.configHome}/workstation/secrets.sops.yaml";

  inStore = builtins.isPath cfg.sopsFile || lib.hasPrefix builtins.storeDir (toString cfg.sopsFile);
  # Exact interpreter with the pinned PyYAML from the locked nixpkgs: no ambient PATH or
  # user site is consulted, and no dependency beyond that existing package set.
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  checker = ../../scripts/secrets_input_check.py;
in
{
  options.workstation.secrets = {
    enable = lib.mkEnableOption "sops-nix runtime secrets from an operator-supplied encrypted file";

    sopsFile = lib.mkOption {
      type = lib.types.path;
      default = if legacyPresent then legacyRepoFile else localFile;
      defaultText = lib.literalExpression ''"''${config.xdg.configHome}/workstation/secrets.sops.yaml"'';
      description = ''
        Encrypted SOPS YAML consumed by sops-nix. Use an absolute string path
        outside the repository; a Nix path literal would copy the file into the
        world-readable Nix store. The in-tree file is a private-source
        compatibility default only.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    sops = {
      defaultSopsFile = cfg.sopsFile;
      # A runtime path is not in the store, so evaluation cannot (and must not) read it.
      validateSopsFiles = inStore;
      age.keyFile = "${config.xdg.configHome}/sops/age/keys.txt";
      secrets = lib.genAttrs secretNames (_: { });
    };

    # Fail closed before the write boundary: no partial generation on a missing
    # or malformed input. Structure only (safe YAML parse, strict schema, ciphertext
    # shape); it never decrypts, never authenticates and never prints values.
    home.activation.workstationSecretsPreflight = lib.mkIf (!inStore) (
      lib.hm.dag.entryBefore [ "writeBoundary" ] ''
        if ! ${python}/bin/python3 -I ${checker} --input ${lib.escapeShellArg (toString cfg.sopsFile)} \
          --age-key ${lib.escapeShellArg config.sops.age.keyFile} \
          ${lib.concatMapStringsSep " " (n: "--require ${lib.escapeShellArg n}") secretNames}; then
          echo "workstation secrets: activation refused (fail closed). See docs/SECRETS_EXAMPLES.md." >&2
          exit 1
        fi
      ''
    );
  };
}
