#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$ROOT/distribution/vfd.conf"

SOURCE="$ROOT/$VFD_BUILD_DIR/images/rootfs.iso9660"
ARTIFACTS="$ROOT/$VFD_ARTIFACT_DIR"
VERSION=$(cat "$ROOT/VERSION")
DESTINATION="$ARTIFACTS/$VFD_ISO_PREFIX-$VERSION-x86_64.iso"

NEEDS_BUILD=0
if [ ! -s "$SOURCE" ]; then
    NEEDS_BUILD=1
else
    for input in \
        "$ROOT/VERSION" \
        "$ROOT/distribution/vfd.conf" \
        "$ROOT/distribution/buildroot.defconfig" \
        "$ROOT/distribution/packages.list" \
        "$ROOT/build/host/Containerfile" \
        "$ROOT/build/host/ubuntu-24.04-packages.txt" \
        "$ROOT/boot/grub.cfg" \
        "$ROOT/boot/grub-bios.cfg" \
        "$ROOT/boot/grub-efi.cfg" \
        "$ROOT/scripts/build.sh"; do
        if [ -f "$input" ] && [ "$input" -nt "$SOURCE" ]; then
            NEEDS_BUILD=1
            break
        fi
    done
    if [ "$NEEDS_BUILD" -eq 0 ] && \
        find "$ROOT/rootfs" "$ROOT/infrastructure/buildroot" \
            -type f -newer "$SOURCE" -print -quit | grep -q .; then
        NEEDS_BUILD=1
    fi
fi

if [ "$NEEDS_BUILD" -eq 1 ]; then
    "$ROOT/scripts/build.sh"
fi

mkdir -p "$ARTIFACTS"
cp "$SOURCE" "$DESTINATION"

if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$DESTINATION" > "$DESTINATION.sha256"
elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$DESTINATION" > "$DESTINATION.sha256"
else
    printf '%s\n' "Ni sha256sum ni shasum ne sont disponibles pour signer l’ISO." >&2
    exit 2
fi
printf 'ISO prête: %s\n' "$DESTINATION"
