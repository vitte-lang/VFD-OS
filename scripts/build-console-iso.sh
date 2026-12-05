#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$ROOT/distribution/vfd.conf"

if [ ! -x "$ROOT/build/out/host-tools/bin/grub-mkrescue" ] \
    || [ ! -f "$ROOT/build/out/grub/i386-pc/modinfo.sh" ] \
    || [ ! -f "$ROOT/build/out/grub/x86_64-efi/modinfo.sh" ]; then
    "$ROOT/scripts/build-host-grub.sh"
fi

if [ "$(uname -s)" = Linux ]; then
    exec python3 "$ROOT/scripts/build-console-iso.py"
fi

ENGINE=${VFD_CONTAINER_ENGINE:-}
if [ -z "$ENGINE" ]; then
    if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
        ENGINE=docker
    elif command -v podman >/dev/null 2>&1; then
        ENGINE=podman
    fi
fi
if [ -z "$ENGINE" ]; then
    printf '%s\n' "Podman ou Docker est requis pour assembler l’ISO live." >&2
    exit 2
fi

IMAGE=vfd-os-buildroot-host:local
if ! "$ENGINE" image inspect "$IMAGE" >/dev/null 2>&1; then
    "$ENGINE" build --file "$ROOT/build/host/Containerfile" --tag "$IMAGE" "$ROOT/build/host"
fi
TARGET_VOLUME=vfd-os-voyager49-target-root
"$ENGINE" run --rm \
    --volume "$ROOT:/workspace" \
    --volume "$TARGET_VOLUME:/workspace/build/out/target-root-voyager_49" \
    --workdir /workspace \
    --entrypoint python3 \
    "$IMAGE" /workspace/scripts/build-console-iso.py
