#!/bin/sh
# WorkstationKit Termux package maintenance. Run inside Termux with `sh`.
# Inventory is the default and reads only the local dpkg database. Install
# and update change packages only with --approved and stop with SKIP offline.
# Install never upgrades installed packages; update touches manifest packages
# only. There is no full or automatic upgrade.
set -eu

usage() {
	echo 'usage: termux-maintenance.sh [inventory|install|update] MANIFEST [--approved]' >&2
	exit 2
}

mode=inventory
case "${1:-}" in inventory | install | update)
	mode=$1
	shift
	;;
esac
[ $# -ge 1 ] || usage
manifest=$1
shift
approved=no
for arg in "$@"; do
	if [ "$arg" = --approved ]; then approved=yes; else usage; fi
done
[ -r "$manifest" ] || {
	echo 'manifest unreadable' >&2
	exit 2
}

packages=$(sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d' "$manifest")
[ -n "$packages" ] || {
	echo 'manifest is empty' >&2
	exit 2
}
for name in $packages; do
	printf '%s\n' "$name" | grep -Eq '^[a-z0-9][a-z0-9+.-]{0,63}$' ||
		{
			echo 'invalid package name in manifest' >&2
			exit 2
		}
done

missing=
for name in $packages; do
	status=$(dpkg-query -W -f='${Status} ${Version}' "$name" 2>/dev/null || true)
	case "$status" in
	'install ok installed '*) echo "INSTALLED $name ${status#install ok installed }" ;;
	*)
		echo "MISSING $name"
		missing="$missing $name"
		;;
	esac
done
[ "$mode" = inventory ] && exit 0

if [ "$approved" != yes ]; then
	if [ "$mode" = install ]; then
		echo "PLAN install:${missing:- none}"
	else echo "PLAN update: manifest packages only"; fi
	echo 'Rerun with --approved after review. Nothing changed.'
	exit 0
fi
if ! timeout 30 apt-get -o Acquire::Retries=0 update >/dev/null 2>&1; then
	echo "SKIP $mode: package repositories unreachable"
	exit 0
fi
case "$mode" in
install)
	[ -n "$missing" ] || {
		echo 'OK nothing to install'
		exit 0
	}
	# shellcheck disable=SC2086 # validated names, word splitting intended
	exec apt-get install --no-upgrade $missing
	;;
update)
	# shellcheck disable=SC2086
	exec apt-get install --only-upgrade $packages
	;;
esac
