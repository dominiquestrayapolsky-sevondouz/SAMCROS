#ifndef SAMCROS_MULTIBOOT2_H
#define SAMCROS_MULTIBOOT2_H

#include <stdint.h>

#define MULTIBOOT2_BOOTLOADER_MAGIC 0x36d76289u
#define MULTIBOOT_TAG_TYPE_END 0u
#define MULTIBOOT_TAG_TYPE_CMDLINE 1u
#define MULTIBOOT_TAG_TYPE_MMAP 6u
#define MULTIBOOT_MEMORY_AVAILABLE 1u

struct multiboot_info {
    uint32_t total_size;
    uint32_t reserved;
} __attribute__((packed));

struct multiboot_tag {
    uint32_t type;
    uint32_t size;
} __attribute__((packed));

struct multiboot_tag_string {
    uint32_t type;
    uint32_t size;
    char string[];
} __attribute__((packed));

struct multiboot_mmap_entry {
    uint64_t addr;
    uint64_t len;
    uint32_t type;
    uint32_t zero;
} __attribute__((packed));

struct multiboot_tag_mmap {
    uint32_t type;
    uint32_t size;
    uint32_t entry_size;
    uint32_t entry_version;
    struct multiboot_mmap_entry entries[];
} __attribute__((packed));

#endif
