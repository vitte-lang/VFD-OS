SHELL := /bin/sh

.PHONY: all build toolchain base iso console-iso test-boot test-console-boot \
	prototype-build prototype-iso prototype-test-boot clean

all: console-iso

build: base

toolchain:
	./vfd build toolchain

base:
	./vfd build base

iso: console-iso

console-iso: base
	./vfd assemble console-iso

test-boot: test-console-boot

test-console-boot: console-iso
	./scripts/test-console-boot.sh

prototype-build:
	./vfd prototype build

prototype-iso:
	./vfd prototype iso

prototype-test-boot:
	./vfd prototype test-boot

clean:
	@if [ -d build/out/buildroot ]; then \
		$(MAKE) -C infrastructure/buildroot O="$(CURDIR)/build/out/buildroot" clean; \
	fi
