#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$ROOT/distribution/vfd.conf"
VERSION=$(cat "$ROOT/VERSION")
ISO="$ROOT/$VFD_ARTIFACT_DIR/$VFD_ISO_PREFIX-$VERSION-x86_64.iso"

"$ROOT/scripts/build-iso.sh"
if ! command -v qemu-system-x86_64 >/dev/null 2>&1; then
    printf '%s\n' "qemu-system-x86_64 est requis pour valider l’amorçage." >&2
    exit 2
fi

exec python3 "$ROOT/scripts/qemu-boot-check.py" "$ISO" "$VFD_QEMU_MEMORY_MB" "$VFD_QEMU_BOOT_TIMEOUT"
