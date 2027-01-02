#include <stdint.h>
#include <stddef.h>
#include "multiboot2.h"
#include "pmm.h"
#include "heap.h"
#include "kernel_state.h"
#include "serial.h"
#include "gfx.h"
#include "desktop.h"
#include "moncrt.h"
#include "interrupts.h"

#define VGA_COLS 80u
#define VGA_ROWS 25u
#define COM1 0x3F8u

enum boot_profile { PROFILE_DESKTOP, PROFILE_CROW, PROFILE_HEADLESS, PROFILE_UNKNOWN };

static volatile uint16_t *const vga = (volatile uint16_t *)0xB8000;
static uint32_t vga_cursor;
static enum boot_profile active_profile = PROFILE_UNKNOWN;
static const struct multiboot_info *boot_info;
pmm_t g_pmm;
heap_t g_heap;
int g_heap_ready;
extern uint8_t _kernel_start[];
extern uint8_t _kernel_end[];

static inline void outb(uint16_t port, uint8_t value) {
    __asm__ volatile ("outb %0, %1" : : "a"(value), "Nd"(port));
}
static inline uint8_t inb(uint16_t port) {
    uint8_t value;
    __asm__ volatile ("inb %1, %0" : "=a"(value) : "Nd"(port));
    return value;
}
static void vga_clear(void) {
    for (uint32_t i = 0; i < VGA_COLS * VGA_ROWS; ++i)
        vga[i] = (uint16_t)' ' | ((uint16_t)0x07 << 8);
    vga_cursor = 0;
}
static void vga_putc(char c, uint8_t color) {
    if (c == '\r') return;
    if (c == '\n') {
        vga_cursor = ((vga_cursor / VGA_COLS) + 1u) * VGA_COLS;
        return;
    }
    if (vga_cursor >= VGA_COLS * VGA_ROWS) vga_cursor = 0;
    vga[vga_cursor++] = (uint16_t)(uint8_t)c | ((uint16_t)color << 8);
}
static void console_write(const char *s, uint8_t color) {
    while (*s) {
        serial_putc(*s);
        vga_putc(*s++, color);
    }
}
static int str_eq(const char *a, const char *b) {
    while (*a && *b && *a == *b) { ++a; ++b; }
    return *a == '\0' && *b == '\0';
}
static int starts_with(const char *s, const char *prefix) {
    while (*prefix) if (*s++ != *prefix++) return 0;
    return 1;
}
static const char *cmdline_from_mbi(const struct multiboot_info *mbi) {
    if (!mbi || mbi->total_size < 16u) return "";
    const uint8_t *base = (const uint8_t *)mbi;
    uint32_t offset = 8u;
    while (offset + sizeof(struct multiboot_tag) <= mbi->total_size) {
        const struct multiboot_tag *tag = (const struct multiboot_tag *)(base + offset);
        if (tag->size < 8u || offset + tag->size > mbi->total_size) break;
        if (tag->type == MULTIBOOT_TAG_TYPE_END) break;
        if (tag->type == MULTIBOOT_TAG_TYPE_CMDLINE && tag->size > 8u)
            return ((const struct multiboot_tag_string *)tag)->string;
        offset = (offset + tag->size + 7u) & ~7u;
    }
    return "";
}
static enum boot_profile parse_profile(uint32_t magic, const struct multiboot_info *mbi) {
    if (magic != MULTIBOOT2_BOOTLOADER_MAGIC) return PROFILE_UNKNOWN;
    const char *cmd = cmdline_from_mbi(mbi);
    if (starts_with(cmd, "profile=desktop")) return PROFILE_DESKTOP;
    if (starts_with(cmd, "profile=crow")) return PROFILE_CROW;
    if (starts_with(cmd, "profile=headless")) return PROFILE_HEADLESS;
    return PROFILE_UNKNOWN;
}
static const char *profile_name(void) {
    switch (active_profile) {
        case PROFILE_DESKTOP: return "GRAPHICAL DESKTOP";
        case PROFILE_CROW: return "CROW ENVIRONMENT";
        case PROFILE_HEADLESS: return "HEADLESS AGENT OS";
        default: return "UNKNOWN / DEFAULT";
    }
}
static void cpu_report(void) {
    uint32_t a, b, c, d;
    char vendor[13];
    __asm__ volatile ("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(0), "c"(0));
    (void)a; (void)c; (void)d;
    *(uint32_t *)&vendor[0] = b;
    __asm__ volatile ("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(0), "c"(0));
    *(uint32_t *)&vendor[4] = d;
    *(uint32_t *)&vendor[8] = c;
    vendor[12] = '\0';
    serial_write("CPU vendor: "); serial_write(vendor); serial_write("\n");
    __asm__ volatile ("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(1), "c"(0));
    serial_write("CPUID signature: "); serial_hex(a); serial_write("\n");
}
static void memory_report(void) {
    if (!boot_info || boot_info->total_size < 16u) {
        serial_write("Memory map: unavailable (no valid Multiboot2 info)\n");
        return;
    }
    const uint8_t *base = (const uint8_t *)boot_info;
    uint32_t offset = 8u;
    uint64_t usable = 0;
    uint32_t regions = 0;
    while (offset + sizeof(struct multiboot_tag) <= boot_info->total_size) {
        const struct multiboot_tag *tag = (const struct multiboot_tag *)(base + offset);
        if (tag->size < 8u || offset + tag->size > boot_info->total_size) break;
        if (tag->type == MULTIBOOT_TAG_TYPE_END) break;
        if (tag->type == MULTIBOOT_TAG_TYPE_MMAP && tag->size >= 16u) {
            const struct multiboot_tag_mmap *mmap = (const struct multiboot_tag_mmap *)tag;
            if (mmap->entry_size >= sizeof(struct multiboot_mmap_entry)) {
                uint32_t pos = 16u;
                while (pos + mmap->entry_size <= tag->size) {
                    const struct multiboot_mmap_entry *entry =
                        (const struct multiboot_mmap_entry *)((const uint8_t *)mmap + pos);
                    if (entry->type == MULTIBOOT_MEMORY_AVAILABLE) {
                        usable += entry->len;
                        ++regions;
                    }
                    pos += mmap->entry_size;
                }
            }
        }
        offset = (offset + tag->size + 7u) & ~7u;
    }
    serial_write("Usable memory regions: "); serial_dec(regions); serial_write("\n");
    serial_write("Total usable memory (MiB): ");
    serial_dec((uint32_t)(usable / (1024u * 1024u)));
    serial_write("\n");
}
static void pmm_report(void) {
    serial_write("PMM frames: ");
    serial_dec(g_pmm.frame_count);
    serial_write(" total, ");
    serial_dec(g_pmm.free_frames);
    serial_write(" free (");
    serial_dec((uint32_t)((g_pmm.free_frames * PMM_FRAME_SIZE) / (1024u * 1024u)));
    serial_write(" MiB)\n");
}
static void heap_report(void) {
    if (!g_heap_ready) {
        serial_write("HEAP: not initialized\n");
        return;
    }
    serial_write("HEAP: ");
    serial_dec(heap_free_bytes(&g_heap));
    serial_write(" free / ");
    serial_dec(heap_total_bytes(&g_heap));
    serial_write(" bytes\n");
}
static void heap_test_command(void) {
    enum { N = 8 };
    void *ptrs[N];
    uint32_t sizes[N] = {32, 64, 100, 200, 300, 400, 512, 700};
    uint32_t ok = 0;

    serial_write("HEAP TEST:\n");
    for (uint32_t i = 0; i < N; ++i) {
        ptrs[i] = heap_alloc(&g_heap, sizes[i]);
        if (ptrs[i]) ++ok;
    }
    serial_write("  allocated ");
    serial_dec(ok);
    serial_write("/8\n");

    for (uint32_t i = 0; i < N; ++i) heap_free(&g_heap, ptrs[i]);
    serial_write("  after free all: ");
    serial_dec(heap_free_bytes(&g_heap));
    serial_write(" free / ");
    serial_dec(heap_total_bytes(&g_heap));
    serial_write(" bytes\n");

    void *again = heap_alloc(&g_heap, 128);
    serial_write("  realloc 128: ");
    serial_dec(again != NULL);
    serial_write(" ok\n");
    heap_free(&g_heap, again);
    serial_write("  after realloc free: ");
    serial_dec(heap_free_bytes(&g_heap));
    serial_write(" free / ");
    serial_dec(heap_total_bytes(&g_heap));
    serial_write(" bytes\n");
}
static void pmm_boot_init(const struct multiboot_info *mbi) {
    uint32_t heap_top = 0;

    if (pmm_init(&g_pmm, PMM_MAX_FRAMES) != 0) {
        serial_write("PMM init failed.\n");
        return;
    }

    if (mbi && mbi->total_size >= 16u) {
        const uint8_t *base = (const uint8_t *)mbi;
        uint32_t offset = 8u;
        while (offset + sizeof(struct multiboot_tag) <= mbi->total_size) {
            const struct multiboot_tag *tag = (const struct multiboot_tag *)(base + offset);
            if (tag->size < 8u || offset + tag->size > mbi->total_size) break;
            if (tag->type == MULTIBOOT_TAG_TYPE_END) break;
            if (tag->type == MULTIBOOT_TAG_TYPE_MMAP && tag->size >= 16u) {
                const struct multiboot_tag_mmap *mmap = (const struct multiboot_tag_mmap *)tag;
                if (mmap->entry_size >= sizeof(struct multiboot_mmap_entry)) {
                    uint32_t pos = 16u;
                    while (pos + mmap->entry_size <= tag->size) {
                        const struct multiboot_mmap_entry *entry =
                            (const struct multiboot_mmap_entry *)((const uint8_t *)mmap + pos);
                        if (entry->type == MULTIBOOT_MEMORY_AVAILABLE) {
                            uint64_t end = entry->addr + entry->len;
                            if (end > heap_top)
                                heap_top = end > 0x10000000u ? 0x10000000u : (uint32_t)end;
                        } else {
                            pmm_reserve_range(&g_pmm, entry->addr, entry->len);
                        }
                        pos += mmap->entry_size;
                    }
                }
            }
            offset = (offset + tag->size + 7u) & ~7u;
        }
    }

    /* Real-mode area, boot parameters, and the running image are not free. */
    pmm_reserve_range(&g_pmm, 0, 1024u * 1024u);
    uint64_t kernel_start = (uint64_t)(uintptr_t)_kernel_start;
    uint64_t kernel_end = (uint64_t)(uintptr_t)_kernel_end;
    pmm_reserve_range(&g_pmm, kernel_start, kernel_end - kernel_start);

    uint64_t heap_base = (uint64_t)(uintptr_t)_kernel_end;
    /* Keep 8 MiB of physical frames outside the heap so later drivers and
     * kernel allocations have a PMM pool to draw from. */
    const uint64_t pmm_headroom = 8u * 1024u * 1024u;
    uint64_t heap_end = heap_top;
    if (heap_end > heap_base + pmm_headroom) heap_end -= pmm_headroom;
    if (heap_end > heap_base && heap_end - heap_base >= 64u) {
        uint32_t heap_size = (uint32_t)(heap_end - heap_base);
        pmm_reserve_range(&g_pmm, heap_base, heap_size);
        if (heap_init(&g_heap, (void *)(uintptr_t)heap_base, heap_size) == 0)
            g_heap_ready = 1;
        else
            serial_write("HEAP init failed.\n");
    }

    pmm_report();
}
static void shell_prompt(void) {
    serial_write("crow> ");
}




/* monC native command catalogue and safe inspection interface.
 * Full language execution and privileged backends are intentionally not implied.
 */
struct monc_root { char letter; const char *name; const char *meaning; };
static const struct monc_root monc_roots[] = {
    {'A',"Anchor","sudo/debug/full authority marker; policy gate required"},
    {'B',"Beer","follow the current Point"},
    {'C',"Caps","compile or encapsulate a validated operation"},
    {'D',"Don","anchor a chain-command"},
    {'E',"Evals","produce a summary/evaluation record"},
    {'F',"Floor","request system resources; capability required"},
    {'G',"Grow","move to the Caps terminal"},
    {'H',"Honcho","revise/encapsulate a mon into 9; ending remains provisional"},
    {'I',"Inca","open architecture"},
    {'J',"Joint","system information segment"},
    {'K',"Ket","freeze/deprioritize GPU or visual jobs; backend not implemented"},
    {'L',"Lap","list/adjust internally connected devices or session"},
    {'M',"Mark","save [[...]] as a quick-action/flag"},
    {'N',"Nap","schedule or sleep a job"},
    {'O',"Oh","Point-to-explain with a 0–9 value"},
    {'P',"Point","identify context, source, destination, or highlighted string"},
    {'Q',"Queue","schedule Nap after a command/task and echo callback"},
    {'R',"Rinse","remove tasks for a purpose-command / clean commands"},
    {'S',"Sort","order files and Nap relationships"},
    {'T',"To","assign compile commands to grouped Naps"},
    {'U',"Usb","save state/log to USB after shutdown"},
    {'V',"Von","end multiple Points in a log / verbose output"},
    {'W',"Word","cross-scan Point with Joint/Evals/Queue structure"},
    {'X',"Xpt","start experience log / connect network"},
    {'Y',"York","remove unnecessary steps / Caps to Nap"},
    {'Z',"Zap","save to USB session"}
};
#define MONC_ROOT_COUNT (sizeof(monc_roots) / sizeof(monc_roots[0]))

static void monc_help(void) {
    serial_write("monC — SAMCROS native language interface\n");
    serial_write("  monc help       this help\n");
    serial_write("  monc list       list all A-Z roots\n");
    serial_write("  monc info A     describe one root (A-Z)\n");
    serial_write("  monc demo       show a safe ternary example\n");
    serial_write("  monc check EXPR check Point/Anchor ternary structure\n");
    serial_write("  monc roots      print compact root index\n");
    serial_write("Expressions are language source, not shell commands.\n");
    serial_write("Inspection/checking does not execute system operations.\n");
}
static void monc_list(void) {
    for (size_t i = 0; i < MONC_ROOT_COUNT; ++i) {
        serial_putc(monc_roots[i].letter); serial_write("  ");
        serial_write(monc_roots[i].name); serial_write(" — ");
        serial_write(monc_roots[i].meaning); serial_write("\n");
    }
}
static void monc_info(char letter) {
    if (letter >= 'a' && letter <= 'z') letter = (char)(letter - 'a' + 'A');
    for (size_t i = 0; i < MONC_ROOT_COUNT; ++i) {
        if (monc_roots[i].letter == letter) {
            serial_putc(monc_roots[i].letter); serial_write(" — ");
            serial_write(monc_roots[i].name); serial_write("\n");
            serial_write(monc_roots[i].meaning); serial_write("\n");
            return;
        }
    }
    serial_write("monC: specify one root letter A-Z.\n");
}
static int contains_text(const char *s, const char *needle) {
    size_t n = 0;
    while (needle[n]) ++n;
    if (n == 0) return 1;
    for (; *s; ++s) {
        size_t i = 0;
        while (i < n && s[i] == needle[i]) ++i;
        if (i == n) return 1;
    }
    return 0;
}
static void monc_check(const char *expr) {
    if (!contains_text(expr, "Point") || !contains_text(expr, "Anchor")) {
        serial_write("monC: REJECT — expression needs Point and Anchor.\n");
        return;
    }
    if (contains_text(expr, "Anchor<0") || contains_text(expr, "Anchor <0")) {
        serial_write("monC: REJECT (<0). Safe base; no operation proceeds.\n");
    } else if (contains_text(expr, "Anchor=5") || contains_text(expr, "Anchor =5")) {
        serial_write("monC: REFLECT (=5). Hold for evidence; no operation proceeds.\n");
    } else if (contains_text(expr, "Anchor>1") || contains_text(expr, "Anchor >1")) {
        serial_write("monC: STRUCTURE VALIDATED (>1). This is not capability authorization.\n");
    } else {
        serial_write("monC: REJECT — unsupported or ambiguous Anchor syntax.\n");
    }
}
static void monc_roots_compact(void) {
    serial_write("A Anchor  B Beer  C Caps  D Don  E Evals  F Floor  G Grow  H Honcho\n");
    serial_write("I Inca    J Joint K Ket   L Lap  M Mark   N Nap    O Oh     P Point\n");
    serial_write("Q Queue   R Rinse S Sort  T To   U Usb    V Von    W Word   X Xpt\n");
    serial_write("Y York    Z Zap\n");
}
static void monc_command(const char *line) {
    if (moncrt_dispatch(line)) return;
    if (str_eq(line, "monc") || str_eq(line, "monc help")) {
        monc_help();
    } else if (str_eq(line, "monc list")) {
        monc_list();
    } else if (str_eq(line, "monc roots")) {
        monc_roots_compact();
    } else if (starts_with(line, "monc info ")) {
        monc_info(line[10]);
    } else if (str_eq(line, "monc demo")) {
        serial_write("Demo source: Point>Anchor>1\n");
        monc_check("Point>Anchor>1");
        serial_write("Demo source: Point>Anchor=5\n");
        monc_check("Point>Anchor=5");
        serial_write("Demo source: Point>Anchor<0\n");
        monc_check("Point>Anchor<0");
    } else if (starts_with(line, "monc check ")) {
        monc_check(line + 11);
    } else {
        serial_write("monC: unknown subcommand. Type 'monc help'.\n");
    }
}

static void crow_shell(void) {
    char line[96];
    serial_write("\nCROW native shell bootstrap\n");
    serial_write("Type 'help' for commands. Input: COM1 serial console.\n");
    for (;;) {
        shell_prompt();
        int n = serial_readline(line, sizeof(line));
        if (n <= 0) continue;
        serial_write("\n");
        serial_write(line);
        serial_write("\n");
        if (str_eq(line, "help")) {
            serial_write("help  about  profile  cpu  mem  pmm  heap  heaptest  ticks  int3  clear  monc  hermes  halt\n");
            serial_write("monc is the native language bootstrap; type 'monc help' or 'hermes help'.\n");
        } else if (str_eq(line, "about")) {
            serial_write("CROW shell bootstrap for SAMCROS Genesis v0.5.\n");
        } else if (str_eq(line, "profile")) {
            serial_write("Active profile: "); serial_write(profile_name()); serial_write("\n");
        } else if (str_eq(line, "cpu")) {
            cpu_report();
        } else if (str_eq(line, "mem")) {
            memory_report();
        } else if (str_eq(line, "pmm")) {
            pmm_report();
        } else if (str_eq(line, "heap")) {
            heap_report();
        } else if (str_eq(line, "heaptest")) {
            heap_test_command();
        } else if (str_eq(line, "ticks")) {
            serial_write("ticks: ");
            serial_dec(ticks_get());
            serial_write(" (PIT 100 Hz)\n");
        } else if (str_eq(line, "int3")) {
            serial_write("triggering breakpoint (#BP)...\n");
            trigger_breakpoint();
            serial_write("int3 returned; kernel still running.\n");
        } else if (str_eq(line, "clear")) {
            vga_clear();
            serial_write("\033[2J\033[H");
        } else if (starts_with(line, "monc") || starts_with(line, "hermes")) {
            monc_command(line);
        } else if (str_eq(line, "halt")) {
            serial_write("CROW: halting CPU.\n");
            for (;;) __asm__ volatile ("cli; hlt");
        } else if (line[0] != '\0') {
            serial_write("Unknown command. Type 'help'.\n");
        }
    }
}
static void halt_forever(void) {
    for (;;) __asm__ volatile ("cli; hlt");
}
void kernel_main(uint32_t magic, const struct multiboot_info *mbi) {
    serial_init();
    boot_info = mbi;
    vga_clear();
    active_profile = parse_profile(magic, mbi);

    serial_write("\n========================================\n");
    serial_write(" SAMCROS GENESIS v0.5.0\n");
    serial_write("========================================\n");
    serial_write("Multiboot2 magic: "); serial_hex(magic); serial_write("\n");
    serial_write("Boot profile: "); serial_write(profile_name()); serial_write("\n");
    serial_write("Kernel entry: PASS\n");

    console_write("SAMCROS GENESIS v0.5.0\n", 0x0B);
    console_write("Foundation release / BIOS + Multiboot2\n\n", 0x07);
    console_write("Boot profile: ", 0x0F);
    console_write(profile_name(), 0x0A);
    console_write("\n", 0x07);

    if (magic != MULTIBOOT2_BOOTLOADER_MAGIC) {
        serial_write("FATAL: invalid Multiboot2 boot magic.\n");
        console_write("FATAL: invalid Multiboot2 boot magic.\n", 0x0C);
        halt_forever();
    }

    cpu_report();
    memory_report();
    (void)pmm_boot_init(boot_info);

    serial_write("GDT init...\n");
    gdt_init();
    serial_write("GDT ok\n");
    serial_write("IDT init...\n");
    interrupts_init();
    serial_write("IDT ok\n");
    __asm__ volatile ("sti");
    serial_write("interrupts enabled\n");

    switch (active_profile) {
        case PROFILE_CROW:
            console_write("\nCROW serial shell ready. Connect to COM1.\n", 0x0A);
            crow_shell();
            break;
        case PROFILE_DESKTOP: {
        if (fb_init(boot_info) == 0) {
            serial_write("DESKTOP: framebuffer ready (");
            serial_dec(g_fb.width);
            serial_write("x");
            serial_dec(g_fb.height);
            serial_write("x");
            serial_dec(g_fb.bpp);
            serial_write(")\n");
            console_write("\nGraphical desktop: window manager and terminal active.\n", 0x0E);
            desktop_run();
        } else {
            serial_write("FATAL: bootloader did not provide a framebuffer.\n");
            console_write("FATAL: no framebuffer for the graphical desktop.\n", 0x0C);
            halt_forever();
        }
        break;
    }
        case PROFILE_HEADLESS:
            serial_write("HEADLESS: serial diagnostics active; agent runtime not yet present.\n");
            console_write("\nHeadless profile active. See serial diagnostics.\n", 0x0A);
            halt_forever();
            break;
        default:
            serial_write("No recognized profile; entering safe halt.\n");
            halt_forever();
    }
}
