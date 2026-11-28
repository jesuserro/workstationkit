#!/usr/bin/env bash
# Reconcile the pinned FirstMate source checkout and mutable FM_HOME.
# Pin source: config/firstmate-pin (exact upstream commit; never track main).
# Does not vendor FirstMate into Dotfiles and does not launch a crew.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOTFILES_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PIN_FILE="${DOTFILES_ROOT}/config/firstmate-pin"

REPO="https://github.com/kunchenguid/firstmate.git"
SHA=""

XDG_DATA_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}"
XDG_STATE_HOME="${XDG_STATE_HOME:-${HOME}/.local/state}"
FIRSTMATE_SRC="${FIRSTMATE_SRC:-${XDG_DATA_HOME}/firstmate-src}"
FM_HOME="${FM_HOME:-${XDG_STATE_HOME}/firstmate}"

usage() {
	cat <<'EOF'
Usage: reconcile-firstmate.sh [--check] [--dry-run]

  --check     Verify the local checkout matches config/firstmate-pin (no writes)
  --dry-run   Print intended actions without mutating the filesystem
EOF
}

MODE="reconcile"
while [[ $# -gt 0 ]]; do
	case "$1" in
	--check)
		MODE="check"
		shift
		;;
	--dry-run)
		DRY_RUN=1
		shift
		;;
	-h | --help)
		usage
		exit 0
		;;
	*)
		echo "ERROR: unknown argument: $1" >&2
		usage >&2
		exit 2
		;;
	esac
done

if [[ ! -f "$PIN_FILE" ]]; then
	echo "ERROR: missing pin file: ${PIN_FILE}" >&2
	exit 1
fi

while IFS='=' read -r key value || [[ -n "${key:-}" ]]; do
	[[ -z "${key:-}" || "$key" =~ ^# ]] && continue
	case "$key" in
	REPO) REPO="$value" ;;
	SHA) SHA="$value" ;;
	esac
done <"$PIN_FILE"

if [[ -z "$SHA" ]]; then
	echo "ERROR: SHA missing from ${PIN_FILE}" >&2
	exit 1
fi

if [[ ! "$SHA" =~ ^[0-9a-f]{40}$ ]]; then
	echo "ERROR: SHA must be a full 40-char commit: ${SHA}" >&2
	exit 1
fi

current_sha() {
	if [[ -d "${FIRSTMATE_SRC}/.git" ]]; then
		git -C "$FIRSTMATE_SRC" rev-parse HEAD 2>/dev/null || true
	fi
}

print_status() {
	echo "REPO=${REPO}"
	echo "PIN_SHA=${SHA}"
	echo "FIRSTMATE_SRC=${FIRSTMATE_SRC}"
	echo "FM_HOME=${FM_HOME}"
	echo "CHECKOUT_SHA=$(current_sha)"
}

if [[ "${DRY_RUN:-0}" == "1" ]]; then
	echo "[dry-run] would ensure FM_HOME directories under ${FM_HOME}"
	if [[ -d "${FIRSTMATE_SRC}/.git" ]]; then
		echo "[dry-run] would fetch and checkout ${SHA} in ${FIRSTMATE_SRC}"
	else
		echo "[dry-run] would clone ${REPO} into ${FIRSTMATE_SRC} and checkout ${SHA}"
	fi
	print_status
	exit 0
fi

if [[ "$MODE" == "check" ]]; then
	if [[ ! -d "${FIRSTMATE_SRC}/.git" ]]; then
		echo "ERROR: FirstMate checkout missing at ${FIRSTMATE_SRC}" >&2
		print_status >&2
		exit 1
	fi
	got="$(current_sha)"
	if [[ "$got" != "$SHA" ]]; then
		echo "ERROR: checkout HEAD ${got:-missing} != pin ${SHA}" >&2
		print_status >&2
		exit 1
	fi
	if [[ ! -d "$FM_HOME" ]]; then
		echo "ERROR: FM_HOME missing at ${FM_HOME}" >&2
		print_status >&2
		exit 1
	fi
	echo "OK: FirstMate checkout matches pin"
	print_status
	exit 0
fi

if ! command -v git >/dev/null 2>&1; then
	echo "ERROR: git is required to reconcile FirstMate" >&2
	exit 127
fi

mkdir -p "$FM_HOME"/{state,data,config,projects}

if [[ -d "${FIRSTMATE_SRC}/.git" ]]; then
	echo "Updating FirstMate checkout at ${FIRSTMATE_SRC}"
	git -C "$FIRSTMATE_SRC" remote set-url origin "$REPO"
	git -C "$FIRSTMATE_SRC" fetch origin "$SHA"
	git -C "$FIRSTMATE_SRC" checkout --detach "$SHA"
else
	echo "Cloning FirstMate into ${FIRSTMATE_SRC}"
	mkdir -p "$(dirname "$FIRSTMATE_SRC")"
	git clone "$REPO" "$FIRSTMATE_SRC"
	git -C "$FIRSTMATE_SRC" fetch origin "$SHA"
	git -C "$FIRSTMATE_SRC" checkout --detach "$SHA"
fi

got="$(current_sha)"
if [[ "$got" != "$SHA" ]]; then
	echo "ERROR: after reconcile HEAD ${got:-missing} != pin ${SHA}" >&2
	exit 1
fi

echo "OK: FirstMate reconciled"
print_status
