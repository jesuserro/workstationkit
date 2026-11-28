#!/usr/bin/env bash
# Explicitly invoked manual APT stage: WSL root via Windows wsl.exe -u root.
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a

emit_event() {
	local state="$1" item="$2" before="${3:-}" after="${4:-}" message="${5:-}"
	printf '@@MAINT@@\t%s\t%s\t%s\t%s\t%s\n' "$state" "${item//$'\t'/ }" "${before//$'\t'/ }" "${after//$'\t'/ }" "${message//$'\t'/ }"
}

case "${1:-}" in
--dry-run)
	echo "DRY_RUN: apt-get update + apt-get upgrade -y (no autoremove, dist-upgrade or reboot)"
	exit 0
	;;
--run) [[ $(id -u) == 0 ]] || {
	echo "root required" >&2
	exit 77
} ;;
*)
	echo "Usage: manual-apt.sh --run|--dry-run" >&2
	exit 2
	;;
esac
exec 9>/run/lock/dotfiles-manual-apt.lock
flock -n 9 || {
	emit_event SKIPPED "APT stage" "" "" "another APT maintenance run is active"
	exit 75
}

work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
snapshot() {
	# binary:Package conditionally adds :arch, whereas apt list names do not.
	# Use the same explicit identity everywhere, retaining foreign architectures.
	dpkg-query -W -f='${Package}:${Architecture}\t${Version}\n' 2>/dev/null | LC_ALL=C sort
}

echo "APT_START=$(date -Iseconds)"
snapshot >"$work/before.tsv"
native_arch="$(dpkg --print-architecture)"
apt-mark showhold 2>/dev/null | LC_ALL=C sort -u >"$work/held.txt" || :
# Strict mode prevents APT from returning 0 after using stale indexes when
# one or more sources could not be refreshed (e.g. W: Failed to fetch).
# Bound the phase so DNS outages do not stall the whole maintenance run.
emit_event RUNNING "package index" "" "" "apt-get update (strict; max 180s)"
if timeout --kill-after=10s 180s apt-get \
	-o APT::Update::Error-Mode=any \
	-o Acquire::Retries=1 \
	-o Acquire::http::Timeout=20 \
	-o Acquire::https::Timeout=20 \
	-o DPkg::Lock::Timeout=180 update; then
	:
else
	rc=$?
	if [[ "$rc" -eq 124 ]]; then
		emit_event FAIL "APT package index" "" "unknown/not verified" "apt-get update timed out after 180s; upgrade blocked"
	else
		emit_event FAIL "APT package index" "" "unknown/not verified" "apt-get update exit=$rc; index refresh incomplete; upgrade blocked"
	fi
	exit "$rc"
fi
LC_ALL=C apt list --upgradable 2>/dev/null |
	sed -nE 's#^([^/:]+)(:[^/]+)?/[^ ]+ ([^ ]+) ([^ ]+) \[upgradable from: ([^]]+)\]$#\1:\4\t\5\t\3#p' |
	LC_ALL=C sort -u >"$work/candidates.tsv" || :
emit_event RUNNING "package upgrade" "" "" "apt-get upgrade"
# C locale keeps the phasing notice parseable; output is still streamed live.
rc=0
LC_ALL=C apt-get -y -o Acquire::Retries=3 -o DPkg::Lock::Timeout=300 \
	-o Dpkg::Options::=--force-confold upgrade 2>&1 | tee "$work/upgrade.log" || rc=$?
if ((rc != 0)); then
	emit_event FAIL "APT upgrade" "" "unknown/not verified" "apt-get upgrade exit=$rc"
	exit "$rc"
fi
snapshot >"$work/after.tsv"
# Ubuntu phased updates are deliberately deferred by APT itself (benign; later
# runs pick them up). Only these exact names are reclassified; every other
# unapplied candidate stays SKIPPED.
awk '/deferred due to phasing:$/ { on = 1; next } on && /^  / { for (i = 1; i <= NF; i++) print $i; next } { on = 0 }' \
	"$work/upgrade.log" | LC_ALL=C sort -u >"$work/phased.txt"

updated=0
while IFS=$'\t' read -r package before; do
	after="$(awk -F '\t' -v name="$package" '$1 == name { print $2; exit }' "$work/after.tsv")"
	if [[ -n "$after" && "$before" != "$after" ]]; then
		emit_event UPDATED "$package" "$before" "$after" "installed versions verified with dpkg-query"
		updated=$((updated + 1))
	fi
done <"$work/before.tsv"

held=0
skipped=0
phased=0
phased_names=""
while IFS=$'\t' read -r package before target; do
	[[ -n "$package" ]] || continue
	after="$(awk -F '\t' -v name="$package" '$1 == name { print $2; exit }' "$work/after.tsv")"
	# Unqualified holds apply to native/all packages, never a foreign arch.
	held_name="$package"
	if [[ "${package##*:}" == "$native_arch" || "$package" == *:all ]]; then
		held_name="${package%:*}"
	fi
	if grep -Fxq -- "$package" "$work/held.txt" || grep -Fxq -- "$held_name" "$work/held.txt"; then
		emit_event HELD "$package" "$before" "${after:-unknown/not verified}" "APT hold preserved; candidate=$target"
		held=$((held + 1))
	elif [[ -z "$after" || "$after" == "$before" ]] && grep -Fxq -e "$package" -e "$held_name" "$work/phased.txt"; then
		# Detail stays in the stage log; the terminal gets one aggregate line.
		echo "PHASED $package $before -> candidate $target"
		phased=$((phased + 1))
		phased_names+="${phased_names:+ }$held_name"
	elif [[ -z "$after" || "$after" == "$before" ]]; then
		emit_event SKIPPED "$package" "$before" "${after:-unknown/not verified}" "candidate=$target was not applied"
		skipped=$((skipped + 1))
	fi
done <"$work/candidates.tsv"

if ((phased > 0)); then
	emit_event PHASED "APT phased updates" "" "$phased deferred" "benign Ubuntu phased rollout, not a failure; APT retries on a later run: $phased_names"
fi
if ((updated == 0 && held == 0 && skipped == 0 && phased == 0)); then
	emit_event UNCHANGED "APT packages" "" "" "no package version changes"
fi
echo "APT_OK=$(date -Iseconds) updated=$updated held=$held skipped=$skipped phased=$phased"
