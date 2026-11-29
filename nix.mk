NIX_MK_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))

.PHONY: nix-check home-build home-build-all pkc-acpx-check workstation-check docker-wsl-doctor firstmate-reconcile firstmate-check herdr-plugins-reconcile herdr-plugins-check

# These targets never install Nix or activate a Home Manager generation.
nix-check:
	@command -v nix >/dev/null 2>&1 || { \
		echo "Nix is not installed. Follow docs/NIX_HOME_MANAGER.md as a human first." >&2; \
		exit 1; \
	}
	nix flake check --no-build --no-update-lock-file

# Selected-profile build owns ./result for human inspection + ./result/activate.
home-build:
	@test -n "$(strip $(NIX_HOME_PROFILE))" || { \
		echo "NIX_HOME_PROFILE is required (for example: jesus@home-wsl)." >&2; \
		exit 1; \
	}
	@command -v nix >/dev/null 2>&1 || { \
		echo "Nix is not installed. Follow docs/NIX_HOME_MANAGER.md as a human first." >&2; \
		exit 1; \
	}
	@set -eu; \
		case "$(NIX_HOME_PROFILE)" in \
			jesus@home-wsl) \
				result_path="$$(python3 "$(NIX_MK_DIR)/scripts/home_mcp_host_selector.py" -- \
					nix build --impure --no-update-lock-file --no-link --print-out-paths \
					'.#homeConfigurations."$(NIX_HOME_PROFILE)".activationPackage')" \
				;; \
			*) \
				result_path="$$(nix build --no-update-lock-file --no-link --print-out-paths \
					'.#homeConfigurations."$(NIX_HOME_PROFILE)".activationPackage')" \
				;; \
		esac; \
		set -- $$result_path; \
		if [ "$$#" -ne 1 ]; then \
			echo "Expected one Home Manager build output, got $$#." >&2; \
			exit 1; \
		fi; \
		result_tmp=".result.tmp.$$$$"; \
		trap 'rm -f "$$result_tmp"' 0 1 2 15; \
		ln -s -- "$$1" "$$result_tmp"; \
		mv -Tf -- "$$result_tmp" result

# Build both WSL profiles without activating and without touching ./result.
# (--no-link: verify-only; activation requires an explicit selected-profile home-build.)
home-build-all:
	@command -v nix >/dev/null 2>&1 || { \
		echo "Nix is not installed. Follow docs/NIX_HOME_MANAGER.md as a human first." >&2; \
		exit 1; \
	}
	nix build --no-update-lock-file --no-link '.#homeConfigurations."jesus@home-wsl".activationPackage'
	nix build --no-update-lock-file --no-link '.#homeConfigurations."jesus@office-wsl".activationPackage'

pkc-acpx-check:
	@command -v nix >/dev/null 2>&1 || { \
		echo "Nix is not installed. Follow docs/NIX_HOME_MANAGER.md as a human first." >&2; \
		exit 1; \
	}
	@nix eval --json --no-update-lock-file \
		'.#homeConfigurations."jesus@home-wsl".config.home.packages' \
		--apply 'ps: builtins.any (p: (p.pname or "") == "acpx") ps' \
		| grep -qx true

# Canonical read-only daily verify: evaluate lock + build both profiles.
# Does not own ./result. Activation remains a separate human mutation gate
# after `make home-build NIX_HOME_PROFILE=...` (see docs/UPDATE.md).
workstation-check: nix-check home-build-all

# Host preflight is explicit: CI can build profiles without a Windows host.
docker-wsl-doctor:
	@python3 "$(CURDIR)/scripts/docker_wsl_doctor.py"

# Pin/reconcile the external FirstMate distro checkout. Never vendors sources.
firstmate-reconcile:
	@bash "$(CURDIR)/scripts/reconcile-firstmate.sh"

firstmate-check:
	@bash "$(CURDIR)/scripts/reconcile-firstmate.sh" --check

# Verify/reconcile frozen default-off Herdr plugins (Memex + reviewr).
# Does not activate Home Manager. Requires HM-published herdr on PATH (and a
# running Herdr server only when a pinned entry still needs freezing).
# Fail-closed: never installs, fetches, links or updates.
herdr-plugins-reconcile:
	@bash "$(CURDIR)/scripts/reconcile-herdr-plugins.sh"

herdr-plugins-check:
	@bash "$(CURDIR)/scripts/reconcile-herdr-plugins.sh" --check
