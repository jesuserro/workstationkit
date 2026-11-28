{
  config,
  lib,
  pkcPackages,
  pkgs,
  ...
}:

# Memex Home Manager ownership for Dotfiles v1.0.26 (previous review).
# Mirrors the shape of upstream programs.memex (nicosuave/memex nix/hm-module.nix)
# with release-safe defaults: no daemon, embeddings, token tracking, reasoning
# indexing, or automatic MCP/skills. On-demand `memex index` only.
let
  cfg = config.programs.memex;
  tomlFormat = pkgs.formats.toml { };
  configSource = tomlFormat.generate "memex-config" cfg.settings;
in
{
  options.programs.memex = {
    enable = lib.mkEnableOption "memex (Dotfiles-pinned release binary)";

    package = lib.mkOption {
      type = lib.types.package;
      default = pkcPackages.memex;
      description = "Memex package (must be the Dotfiles/Nix-owned binary).";
    };

    daemon.enable = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Home Manager managed memex daemon. Dotfiles v1.0.26 keeps this false:
        no continuous index service, Web UI service, or MCP daemon.
      '';
    };

    settings = lib.mkOption {
      type = tomlFormat.type;
      default = {
        embeddings = false;
        include_reasoning = false;
        token_usage = false;
        auto_index_on_search = false;
      };
      description = ''
        Written to ~/.memex/config.toml. v1.0.26 defaults disable embeddings,
        reasoning indexing, token tracking, and automatic search-time reindex.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = !cfg.daemon.enable;
        message = "programs.memex.daemon.enable must stay false for Dotfiles v1.0.26 (#342).";
      }
      {
        assertion = (cfg.settings.embeddings or false) == false;
        message = "programs.memex.settings.embeddings must stay false for Dotfiles v1.0.26 (#342).";
      }
      {
        assertion = (cfg.settings.include_reasoning or false) == false;
        message = "programs.memex.settings.include_reasoning must stay false for Dotfiles v1.0.26 (#342).";
      }
      {
        assertion = (cfg.settings.token_usage or false) == false;
        message = "programs.memex.settings.token_usage must stay false for Dotfiles v1.0.26 (#342).";
      }
      {
        assertion = (cfg.settings.auto_index_on_search or false) == false;
        message = "programs.memex.settings.auto_index_on_search must stay false (on-demand index only).";
      }
      {
        assertion = (cfg.settings.index_service_mode or "interval") != "continuous";
        message = "programs.memex.settings.index_service_mode must not be continuous.";
      }
      {
        assertion = !(cfg.settings.index_service_web_ui or false);
        message = "programs.memex.settings.index_service_web_ui must stay false.";
      }
      {
        assertion = !(cfg.settings.index_service_mcp or false);
        message = "programs.memex.settings.index_service_mcp must stay false.";
      }
    ];

    home.packages = [ cfg.package ];

    home.file.".memex/config.toml" = lib.mkIf (cfg.settings != { }) {
      source = configSource;
    };
  };
}
