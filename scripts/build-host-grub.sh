#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
GRUB_SOURCE="$ROOT/boot/grub"
GRUB_PREFIX="$ROOT/build/out/host-tools"
GRUB_LIBDIR="$ROOT/build/out"
GRUB_TOOLCHAIN="$ROOT/build/out/toolchain-voyager_49/bin"
GRUB_BUILDER_IMAGE=vfd-os-grub-builder:fonts
GRUB_STATE="$ROOT/build/out/grub"
GRUB_MARKER="$GRUB_STATE/.vfd-source-revision"
GRUB_REVISION=$(git -C "$GRUB_SOURCE" rev-parse HEAD)
GRUB_SIGNATURE="$GRUB_REVISION:i386-text-link-base:unicode-font"

if [ "$(uname -s)" != Linux ]; then
    ENGINE=${VFD_CONTAINER_ENGINE:-}
    if [ -z "$ENGINE" ]; then
        if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
            ENGINE=docker
        elif command -v podman >/dev/null 2>&1; then
            ENGINE=podman
        fi
    fi
    if [ -z "$ENGINE" ]; then
        printf '%s\n' "Podman ou Docker est requis pour compiler GRUB dans un environnement Linux." >&2
        exit 2
    fi
    if ! "$ENGINE" image inspect "$GRUB_BUILDER_IMAGE" >/dev/null 2>&1; then
        "$ENGINE" build --file "$ROOT/build/host/Containerfile" --tag "$GRUB_BUILDER_IMAGE" "$ROOT/build/host"
    fi
    exec "$ENGINE" run --rm \
        --volume "$ROOT:/workspace" \
        --workdir /workspace \
        --env VFD_GRUB_BUILD_JOBS \
        --entrypoint /workspace/scripts/build-host-grub.sh \
        "$GRUB_BUILDER_IMAGE"
fi

if [ -x "$GRUB_PREFIX/bin/grub-mkrescue" ] \
    && [ -x "$GRUB_PREFIX/bin/grub-mkimage" ] \
    && [ -f "$GRUB_STATE/x86_64-efi/modinfo.sh" ] \
    && [ -f "$GRUB_STATE/i386-pc/modinfo.sh" ] \
    && [ -f "$GRUB_MARKER" ] \
    && [ "$(cat "$GRUB_MARKER")" = "$GRUB_SIGNATURE" ]; then
    printf 'GRUB %s est déjà construit pour BIOS et UEFI.\n' "$GRUB_REVISION"
    exit 0
fi

for tool in autoconf automake autopoint bison flex gcc git make patch python3 xorriso; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        printf 'Prérequis GRUB absent du conteneur hôte : %s\n' "$tool" >&2
        exit 2
    fi
done
for tool in gcc objcopy nm ranlib strip; do
    if [ ! -x "$GRUB_TOOLCHAIN/x86_64-vfdos-linux-gnu-$tool" ]; then
        printf 'Outil croisé VFD absent : %s\n' "$GRUB_TOOLCHAIN/x86_64-vfdos-linux-gnu-$tool" >&2
        exit 2
    fi
done

if [ -n "${VFD_GRUB_BUILD_JOBS:-}" ]; then
    JOBS=$VFD_GRUB_BUILD_JOBS
else
    JOBS=$(getconf _NPROCESSORS_ONLN 2>/dev/null || printf '2')
fi
case "$JOBS" in
    ''|*[!0-9]*|0) printf 'VFD_GRUB_BUILD_JOBS doit être un entier positif : %s\n' "$JOBS" >&2; exit 2 ;;
esac

mkdir -p "$ROOT/build/out" "$GRUB_PREFIX/bin" "$GRUB_STATE"
LOG_DIR="$ROOT/build/out/logs"
mkdir -p "$LOG_DIR"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/vfd-grub-build.XXXXXX")
trap 'rm -rf "$WORK"' EXIT HUP INT TERM
SOURCE="$WORK/source"
mkdir -p "$SOURCE"
tar -C "$GRUB_SOURCE" --exclude=.git -cf - . | tar -C "$SOURCE" -xf -

cd "$SOURCE"
if ! ./bootstrap --skip-po > "$LOG_DIR/grub-bootstrap.log" 2>&1; then
    tail -n 100 "$LOG_DIR/grub-bootstrap.log" >&2
    exit 1
fi

build_platform() {
    platform=$1
    target=$2
    build="$WORK/build-$platform"
    mkdir -p "$build"
    (
        cd "$build"
        if [ ! -x "$SOURCE/configure" ]; then
            printf 'Le bootstrap GRUB n’a pas généré configure : %s\n' "$SOURCE/configure" >&2
            exit 1
        fi
        if ! TARGET_CC="$GRUB_TOOLCHAIN/x86_64-vfdos-linux-gnu-gcc" \
            TARGET_OBJCOPY="$GRUB_TOOLCHAIN/x86_64-vfdos-linux-gnu-objcopy" \
            TARGET_NM="$GRUB_TOOLCHAIN/x86_64-vfdos-linux-gnu-nm" \
            TARGET_RANLIB="$GRUB_TOOLCHAIN/x86_64-vfdos-linux-gnu-ranlib" \
            TARGET_STRIP="$GRUB_TOOLCHAIN/x86_64-vfdos-linux-gnu-strip" \
            "$SOURCE/configure" \
            --target="$target" \
            --with-platform="$platform" \
            --prefix="$GRUB_PREFIX" \
            --libdir="$GRUB_LIBDIR" \
            --disable-werror \
            --with-unifont=/usr/share/fonts/opentype/unifont/unifont.otf \
            --disable-grub-mount \
            --disable-device-mapper \
            --disable-libzfs \
            --disable-liblzma > "$LOG_DIR/grub-$platform-configure.log" 2>&1; then
            tail -n 100 "$LOG_DIR/grub-$platform-configure.log" >&2
            exit 1
        fi
        if [ "$platform" = pc ]; then
            IMAGE_BASE_FLAG=-Wl,-Ttext
        else
            IMAGE_BASE_FLAG=
        fi
        if ! make -s -j"$JOBS" ${IMAGE_BASE_FLAG:+TARGET_IMG_BASE_LDOPT=$IMAGE_BASE_FLAG} \
            > "$LOG_DIR/grub-$platform-build.log" 2>&1; then
            tail -n 100 "$LOG_DIR/grub-$platform-build.log" >&2
            exit 1
        fi
        if ! make -s install ${IMAGE_BASE_FLAG:+TARGET_IMG_BASE_LDOPT=$IMAGE_BASE_FLAG} \
            > "$LOG_DIR/grub-$platform-install.log" 2>&1; then
            tail -n 100 "$LOG_DIR/grub-$platform-install.log" >&2
            exit 1
        fi
    )
}

build_platform pc i386-vfdos-linux-gnu
build_platform efi x86_64-vfdos-linux-gnu

for output in \
    "$GRUB_PREFIX/bin/grub-mkrescue" \
    "$GRUB_PREFIX/bin/grub-mkimage" \
    "$GRUB_STATE/i386-pc/modinfo.sh" \
    "$GRUB_STATE/i386-pc/normal.mod" \
    "$GRUB_STATE/i386-pc/linux.mod" \
    "$GRUB_STATE/x86_64-efi/modinfo.sh" \
    "$GRUB_STATE/x86_64-efi/normal.mod" \
    "$GRUB_STATE/x86_64-efi/linux.mod" \
    "$GRUB_PREFIX/share/grub/unicode.pf2"; do
    if [ ! -s "$output" ]; then
        printf 'Fichier GRUB attendu absent après installation : %s\n' "$output" >&2
        exit 1
    fi
done
"$GRUB_PREFIX/bin/grub-mkrescue" --version
printf '%s\n' "$GRUB_SIGNATURE" > "$GRUB_MARKER"
printf 'GRUB %s construit depuis boot/grub pour BIOS i386-pc et UEFI x86_64-efi.\n' "$GRUB_REVISION"
