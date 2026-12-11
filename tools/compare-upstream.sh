#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
if [ "$#" -ne 3 ]; then
	echo "Usage: sh tools/compare-upstream.sh UPSTREAM_CHECKOUT BASE TARGET" >&2
	exit 2
fi
repo=$1
base=$(git -C "$repo" rev-parse --verify --end-of-options "$2^{commit}")
target=$(git -C "$repo" rev-parse --verify --end-of-options "$3^{commit}")
printf 'Comparing %s to %s\n' "$base" "$target"
git -C "$repo" diff --name-status --find-renames "$base" "$target"
printf '\nAddress-provider code changes\n'
git -C "$repo" diff --find-renames -G 'woocommerce_address_providers|[Aa]ddress[_-]?([Aa]utocomplete|[Pp]rovider)|get_address_autocomplete_token' "$base" "$target" --
