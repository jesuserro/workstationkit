{ config, lib, pkgs, ... }:

let
  # Keep only the upstream completion, not the CLI/daemon, in the shell closure.
  # A nested store directory has a secure parent for compaudit (unlike
  # /nix/store itself) and needs no mutable home symlink at shell startup.
  dockerCompletion = pkgs.runCommand "docker-zsh-completion" { } ''
    install -Dm444 ${pkgs.docker-client}/share/zsh/site-functions/_docker $out/share/zsh/site-functions/_docker
  '';
in
{
  home = {
    sessionPath = [
      "$HOME/.local/bin"
      "$HOME/.npm-global/bin"
      "/usr/bin"
    ];

    sessionVariables = {
      EDITOR = "vim";
      VISUAL = "vim";
      NPM_CONFIG_PREFIX = "${config.home.homeDirectory}/.npm-global";
      PYTHON_CONFIGURE_OPTS = "--enable-shared";
      VIRTUAL_ENV_DISABLE_PROMPT = "1";
      POETRY_VENV_IN_PROJECT = "1";
      POETRY_CACHE_DIR = "${config.home.homeDirectory}/.cache/pypoetry";
      PIP_REQUIRE_VIRTUALENV = "true";
      PIP_DISABLE_PIP_VERSION_CHECK = "1";
    };
  };

  programs = {
    zsh = {
      enable = true;
      dotDir = config.home.homeDirectory;
      enableCompletion = true;
      completionInit = ''
        # compinit skips later duplicate names before opening them, including
        # Docker Desktop's dangling vendor _docker while its mount is absent.
        fpath=("${dockerCompletion}/share/zsh/site-functions" $fpath)
        autoload -U compinit && compinit
      '';
      autosuggestion.enable = true;
      syntaxHighlighting.enable = true;
      historySubstringSearch = {
        enable = true;
        searchUpKey = [
          "^[[A"
          "\\eOA"
        ];
        searchDownKey = [
          "^[[B"
          "\\eOB"
        ];
      };

      history = {
        path = "$HOME/.local/share/zsh/history";
        size = 50000;
        save = 50000;
        ignoreDups = true;
        expireDuplicatesFirst = true;
        share = true;
      };

      initContent = lib.mkOrder 1000 ''
        # User-owned behavior kept as small versioned files, independent of
        # any shell framework stack.
        setopt interactive_comments
        # Canonical checkout root. Precedence: WORKSTATIONKIT_ROOT, a legacy
        # DOTFILES_DIR set by the caller, ~/workstationkit, then the pre-cutover
        # ~/dotfiles. DOTFILES_DIR is re-exported for existing external consumers.
        if [ -z "''${WORKSTATIONKIT_ROOT:-}" ]; then
          if [ -n "''${DOTFILES_DIR:-}" ] && [ -d "$DOTFILES_DIR" ]; then
            WORKSTATIONKIT_ROOT="$DOTFILES_DIR"
          elif [ -d "$HOME/workstationkit" ]; then
            WORKSTATIONKIT_ROOT="$HOME/workstationkit"
          else
            WORKSTATIONKIT_ROOT="$HOME/dotfiles"
          fi
        fi
        export WORKSTATIONKIT_ROOT
        export DOTFILES_DIR="$WORKSTATIONKIT_ROOT"
        source ${../../aliases}
        source ${../../zsh/30-python.zsh}
        source ${../../zsh/50-aliases-dotfiles.zsh}
        source ${../../zsh/55-aliases-azure.zsh}

        [[ -r "$HOME/.zshrc.local" ]] && source "$HOME/.zshrc.local"
      '';
    };

    starship = {
      enable = true;
      enableZshIntegration = true;
      settings = {
        add_newline = false;
        format = "$username@$hostname $directory$git_branch$git_status$line_break$character";

        username = {
          show_always = true;
          format = "[$user]($style)";
        };
        hostname = {
          ssh_only = false;
          format = "[$hostname]($style)";
        };
        directory = {
          home_symbol = config.home.homeDirectory;
          truncation_length = 0;
          truncate_to_repo = false;
          fish_style_pwd_dir_length = 0;
          use_logical_path = false;
        };
        git_branch = {
          symbol = "git:";
          format = "[$symbol$branch]($style) ";
          truncation_length = 9223372036854775807;
          truncation_symbol = "";
        };
        character = {
          success_symbol = "[❯](bold green)";
          error_symbol = "[❯](bold red)";
        };
      };
    };

    zoxide = {
      enable = true;
      enableZshIntegration = true;
    };

    fzf = {
      enable = true;
      enableZshIntegration = true;
    };
  };
}
