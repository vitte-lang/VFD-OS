#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
. "$ROOT/distribution/vfd.conf"
ISO="$ROOT/$VFD_ARTIFACT_DIR/VFD-voyager_49-console-x86_64.iso"

if [ "$(uname -s)" = Linux ] && command -v qemu-system-x86_64 >/dev/null 2>&1; then
    exec python3 "$ROOT/scripts/qemu-boot-check.py" "$ISO" "$VFD_QEMU_MEMORY_MB" "$VFD_QEMU_BOOT_TIMEOUT"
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
    printf '%s\n' "Podman ou Docker est requis pour tester l’ISO avec QEMU." >&2
    exit 2
fi

IMAGE=vfd-os-buildroot-host:local
if ! "$ENGINE" image inspect "$IMAGE" >/dev/null 2>&1; then
    "$ENGINE" build --file "$ROOT/build/host/Containerfile" --tag "$IMAGE" "$ROOT/build/host"
fi
"$ENGINE" run --rm \
    --volume "$ROOT:/workspace" \
    --workdir /workspace \
    --entrypoint python3 \
    "$IMAGE" /workspace/scripts/qemu-boot-check.py \
    "/workspace/$VFD_ARTIFACT_DIR/VFD-voyager_49-console-x86_64.iso" \
    "$VFD_QEMU_MEMORY_MB" "$VFD_QEMU_BOOT_TIMEOUT"
