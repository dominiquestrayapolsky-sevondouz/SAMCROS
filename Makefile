BUILD := build
ISO_ROOT := $(BUILD)/iso
KERNEL := $(BUILD)/samcros-kernel.elf
ISO := $(BUILD)/samcros-genesis-v0.5.iso

CC ?= gcc
AS ?= as
LD ?= ld
PYTHON ?= python3

DEMO_PATHS := Makefile .gitignore agents scripts tests README.md CHANGELOG.md .github/workflows docs/AGENT_SYSTEM.md docs/AGENT_SYSTEM_STARTUP.md docs/AGENT_SYSTEM_HANDOVER.md docs/AGENT_SYSTEM_NEXT_PLAN.md docs/AGENT_SYSTEM_PHASE_REPORT.md docs/AGENT_SYSTEM_P1_REPORT.md docs/AGENT_SYSTEM_P2_PLAN.md docs/AGENT_SYSTEM_P2_REPORT.md docs/BUILD_STATUS.md docs/p2 tests/p2 tests/fixtures/monc_p2

CFLAGS := -m32 -std=gnu11 -ffreestanding -fno-pie -fno-stack-protector \
          -fno-builtin -fno-asynchronous-unwind-tables -fno-unwind-tables \
          -Wall -Wextra -Werror -O2 -Ikernel/include
ASFLAGS := --32
LDFLAGS := -m elf_i386 -T kernel/linker.ld -nostdlib

.PHONY: all kernel iso clean validate crow-test monc-test native-monc-test test check-tools version-check pmm-test heap-test demo-e2e boot-stress verify-evidence p2-interfaces p2-runtime p2-e2e
all: iso

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/boot.o: kernel/src/boot.S | $(BUILD)
	$(AS) $(ASFLAGS) $< -o $@

$(BUILD)/kernel.o: kernel/src/kernel.c kernel/include/multiboot2.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/pmm.o: kernel/src/pmm.c kernel/include/pmm.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/heap.o: kernel/src/heap.c kernel/include/heap.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/serial.o: kernel/src/serial.c kernel/include/serial.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/gfx.o: kernel/src/gfx.c kernel/include/gfx.h kernel/include/font8x8.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/moncrt.o: kernel/src/moncrt.c kernel/include/moncrt.h kernel/include/kernel_state.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/desktop.o: kernel/src/desktop.c kernel/include/desktop.h kernel/include/moncrt.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/interrupts_asm.o: kernel/src/interrupts.S kernel/include/interrupts.h | $(BUILD)
	$(AS) $(ASFLAGS) $< -o $@

$(BUILD)/vga_mode_asm.o: kernel/src/vga_mode.S | $(BUILD)
	$(AS) $(ASFLAGS) $< -o $@

$(BUILD)/interrupts_c.o: kernel/src/interrupts.c kernel/include/interrupts.h | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

kernel: $(KERNEL)

$(KERNEL): $(BUILD)/boot.o $(BUILD)/kernel.o $(BUILD)/pmm.o $(BUILD)/heap.o \
           $(BUILD)/serial.o $(BUILD)/gfx.o $(BUILD)/moncrt.o $(BUILD)/desktop.o \
           $(BUILD)/interrupts_asm.o $(BUILD)/interrupts_c.o \
           $(BUILD)/vga_mode_asm.o
	$(LD) $(LDFLAGS) -o $@ $^

validate: $(KERNEL)
	$(PYTHON) scripts/validate-kernel.py $(KERNEL)

check-tools:
	@command -v grub-mkrescue >/dev/null || (echo "missing grub-mkrescue"; exit 1)
	@command -v xorriso >/dev/null || (echo "missing xorriso"; exit 1)

iso: check-tools validate
	rm -rf $(ISO_ROOT)
	mkdir -p $(ISO_ROOT)/boot/grub
	cp $(KERNEL) $(ISO_ROOT)/boot/samcros-kernel.elf
	cp boot/grub/grub.cfg $(ISO_ROOT)/boot/grub/grub.cfg
	grub-mkrescue -o $(ISO) $(ISO_ROOT)
	@echo "ISO created: $(ISO)"

crow-test:
	$(PYTHON) -m unittest discover -s tests -p 'test_crowasm.py' -v

monc-test:
	$(PYTHON) -m unittest discover -s tests -p 'test_monc.py' -v

native-monc-test:
	$(PYTHON) -m unittest discover -s tests -p 'test_native_monc.py' -v

test: version-check pmm-test heap-test
	$(PYTHON) -m unittest discover -s tests -v

BRANCH ?= feat/agent-system

.PHONY: demo-e2e

demo-e2e:
	$(PYTHON) -m agents demo --branch $(BRANCH) --paths $(DEMO_PATHS)
	$(PYTHON) scripts/verify_evidence.py

BOOT_STRESS_RUNS ?= 10

.PHONY: boot-stress

boot-stress:
	$(PYTHON) scripts/boot_stress.py --runs $(BOOT_STRESS_RUNS)

.PHONY: verify-evidence

verify-evidence:
	$(PYTHON) scripts/verify_evidence.py

P2_C_HARNESS := crates/monc-core/target/p2_monc_interop
P2_LIB := crates/monc-core/target/debug/libmonc_core.a
.PHONY: p2-interfaces p2-runtime p2-e2e

p2-interfaces: monc-abi-test
	gcc -std=c11 -Wall -Wextra -Werror -Icrates/monc-core/include \
		tests/p2/monc_p2_interop.c \
		$(P2_LIB) \
		-ldl -lpthread -lm -o $(P2_C_HARNESS)
	$(PYTHON) scripts/monc_interop.py --c-harness $(P2_C_HARNESS)
	$(PYTHON) -m unittest discover -s tests -p 'test_p2_interfaces.py' -v

p2-runtime:
	$(PYTHON) scripts/p2_runtime_boundary.py --repo . --iso $(ISO) \
		--out agents/state/p2-runtime/$$(date -u +%Y%m%dT%H%M%SZ)

p2-e2e: p2-interfaces p2-runtime
	$(PYTHON) -m agents demo --branch $(BRANCH) --paths $(DEMO_PATHS)
	$(PYTHON) scripts/verify_evidence.py

version-check:
	$(PYTHON) scripts/check_version.py

clean:
	rm -rf $(BUILD)

.PHONY: monc-rust-test

monc-rust-test:
	cargo test --manifest-path crates/monc-core/Cargo.toml --locked

.PHONY: monc-abi-test

monc-abi-test:
	cargo build --manifest-path crates/monc-core/Cargo.toml
	gcc -std=c11 -Wall -Wextra -Werror \
		-Icrates/monc-core/include \
		tests/abi/monc_abi_smoke.c \
		crates/monc-core/target/debug/libmonc_core.a \
		-ldl -lpthread -lm \
		-o crates/monc-core/target/monc-abi-smoke

.PHONY: pmm-test

pmm-test: $(BUILD)/test_pmm
	$(BUILD)/test_pmm

$(BUILD)/test_pmm: tests/test_pmm.c kernel/src/pmm.c kernel/include/pmm.h | $(BUILD)
	$(CC) -std=c11 -Wall -Wextra -Werror -Ikernel/include tests/test_pmm.c kernel/src/pmm.c -o $@

.PHONY: heap-test

heap-test: $(BUILD)/test_heap
	$(BUILD)/test_heap

$(BUILD)/test_heap: tests/test_heap.c kernel/src/heap.c kernel/include/heap.h | $(BUILD)
	$(CC) -std=c11 -Wall -Wextra -Werror -Ikernel/include tests/test_heap.c kernel/src/heap.c -o $@
