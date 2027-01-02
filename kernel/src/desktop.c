#include <stdint.h>
#include <stddef.h>

#include "desktop.h"
#include "gfx.h"
#include "serial.h"
#include "moncrt.h"
#include "kernel_state.h"
#include "heap.h"
#include "pmm.h"

/* ------------------------------------------------------------------ */
/* tiny helpers                                                        */
/* ------------------------------------------------------------------ */

static void memset_local(void *dst, int c, size_t n) {
    unsigned char *p = (unsigned char *)dst;
    while (n--) *p++ = (unsigned char)c;
}

static int streq(const char *a, const char *b) {
    if (!a || !b) return a == b;
    while (*a && *b && *a == *b) { ++a; ++b; }
    return *a == *b && *b == '\0';
}

static int starts_with(const char *s, const char *prefix) {
    if (!s || !prefix) return 0;
    while (*prefix) if (*s++ != *prefix++) return 0;
    return 1;
}

/* ------------------------------------------------------------------ */
/* palette (0x00RRGGBB)                                                */
/* ------------------------------------------------------------------ */

#define COL_BG          0x0b0f14
#define COL_WALL        0x0e1420
#define COL_PANEL       0x111820
#define COL_BORDER      0x1f2937
#define COL_TITLE       0x1d4ed8
#define COL_TITLE_INACTIVE 0x152030
#define COL_TITLE_FG    0xf8fafc
#define COL_TEXT        0xd7e0ea
#define COL_DIM         0x7b8aa0
#define COL_ACCENT      0x22d3ee
#define COL_GREEN       0x9fe8c9
#define COL_BAD         0xf87171
#define COL_WARN        0xfacc15
#define COL_TERM_BG     0x080b0f
#define COL_TERM_TEXT   0x9fe8c9
#define COL_TERM_PROMPT 0x22d3ee

/* ------------------------------------------------------------------ */
/* terminal scrollback                                                 */
/* ------------------------------------------------------------------ */

#define TERM_COLS 80
#define TERM_ROWS 60

static char term_lines[TERM_ROWS][TERM_COLS + 1];
static int term_row;
static int term_col;

static char input[128];
static int input_len;

static void term_scroll(void) {
    for (int r = 1; r < TERM_ROWS; ++r) {
        for (int c = 0; c <= TERM_COLS; ++c) term_lines[r - 1][c] = term_lines[r][c];
    }
    memset_local(term_lines[TERM_ROWS - 1], 0, (TERM_COLS + 1) * sizeof(char));
}

static void term_newline(void) {
    term_col = 0;
    if (term_row >= TERM_ROWS - 2) {
        term_scroll();
        term_row = TERM_ROWS - 2;
    } else {
        ++term_row;
    }
}

static void term_putc(char c) {
    if (c == '\n') { term_newline(); return; }
    if (c == '\r') { term_col = 0; return; }
    if (c == '\b') {
        if (term_col > 0) { --term_col; term_lines[term_row][term_col] = ' '; }
        return;
    }
    if (term_col >= TERM_COLS) term_newline();
    term_lines[term_row][term_col++] = c;
    term_lines[term_row][term_col] = '\0';
}

static void term_puts(const char *s) {
    for (const char *p = s; *p; ++p) term_putc(*p);
    if (term_row > TERM_ROWS - 2) term_row = TERM_ROWS - 2;
    term_col = 0;
}

static void term_sink(const char *s) {
    term_puts(s);
    serial_write(s);
}

/* ------------------------------------------------------------------ */
/* windows                                                              */
/* ------------------------------------------------------------------ */

typedef enum { WIN_TERM = 0, WIN_HERMES = 1, WIN_SYS = 2 } win_kind;

typedef struct {
    int x, y, w, h;
    int focused;
    win_kind kind;
    char title[40];
} window_t;

static window_t wins[3];

static void draw_window_frame(const window_t *w) {
    fb_fill_rect(w->x + 2, w->y + 3, w->w, w->h, 0x00000000);
    fb_fill_rect(w->x, w->y, w->w, w->h, COL_PANEL);
    fb_rect(w->x, w->y, w->w, w->h, COL_BORDER);
    fb_fill_rect(w->x, w->y, w->w, 20, w->focused ? COL_TITLE : COL_TITLE_INACTIVE);
    fb_text(w->x + 6, w->y + 5, w->title, COL_TITLE_FG);
    if (w->focused) fb_fill_rect(w->x, w->y + 19, w->w, 2, COL_ACCENT);
    fb_fill_rect(w->x + 1, w->y + 22, w->w - 2, w->h - 23,
                 w->kind == WIN_TERM ? COL_TERM_BG : COL_PANEL);
}

static void draw_terminal_body(const window_t *w) {
    int x = w->x + 4;
    int y = w->y + 24;
    for (int r = 0; r < TERM_ROWS; ++r)
        fb_text(x, y + r * 8, term_lines[r], COL_TERM_TEXT);

    /* input line on the last row */
    char line[160];
    int n = 0;
    const char *prompt = "crow> ";
    for (const char *p = prompt; *p && n < (int)sizeof(line) - 1; ++p) line[n++] = *p;
    for (int i = 0; i < input_len && n < (int)sizeof(line) - 1; ++i) line[n++] = input[i];
    line[n] = '\0';
    fb_text(x, (w->y + 24) + (TERM_ROWS - 1) * 8, line, COL_TERM_PROMPT);
    /* cursor block after the typed text */
    fb_fill_rect(x + (6 + input_len) * 8, (w->y + 24) + (TERM_ROWS - 1) * 8, 8, 8, COL_ACCENT);
}

static void fmt_num(char *buf, size_t cap, unsigned v) {
    char tmp[12];
    int n = 0;
    if (v == 0) { if (cap) buf[0] = '0'; return; }
    while (v && n < 12) { tmp[n++] = (char)('0' + v % 10u); v /= 10u; }
    if (cap == 0) return;
    int i = 0;
    while (n && i < (int)cap - 1) buf[i++] = tmp[--n];
    buf[i] = '\0';
}

static void draw_sys_body(const window_t *w) {
    int x = w->x + 6;
    int y = w->y + 26;

    fb_text(x, y, "CAPABILITIES", COL_ACCENT);
    fb_text(x, y + 10, "mem.read       grant", COL_GREEN);
    fb_text(x, y + 20, "heap.test      grant", COL_GREEN);
    fb_text(x, y + 30, "screen.write   grant", COL_GREEN);
    fb_text(x, y + 40, "log.write      grant", COL_GREEN);
    fb_text(x, y + 50, "agent.step     grant", COL_GREEN);
    fb_text(x, y + 60, "fs.write       DENIED", COL_BAD);
    fb_text(x, y + 70, "kernel.panic   DENIED", COL_BAD);

    fb_text(x, y + 90, "MEMORY", COL_ACCENT);
    fb_text(x, y + 100, "total", COL_DIM);
    fb_text(x + 40, y + 100, "free", COL_DIM);
    char buf[64];
    fmt_num(buf, sizeof(buf), (unsigned)((g_pmm.frame_count * PMM_FRAME_SIZE) / (1024u * 1024u)));
    fb_text(x + 40, y + 100, buf, COL_TEXT);
    fmt_num(buf, sizeof(buf), (unsigned)((g_pmm.free_frames * PMM_FRAME_SIZE) / (1024u * 1024u)));
    fb_text(x + 100, y + 100, buf, COL_TEXT);

    fb_text(x, y + 120, "HEAP", COL_ACCENT);
    fb_text(x, y + 130, "free/total", COL_DIM);
    fmt_num(buf, sizeof(buf), heap_free_bytes(&g_heap));
    fb_text(x + 60, y + 130, buf, COL_TEXT);
    fmt_num(buf, sizeof(buf), heap_total_bytes(&g_heap));
    fb_text(x + 140, y + 130, buf, COL_TEXT);

    fb_text(x, y + 160, "HERMES", COL_ACCENT);
    fb_text(x, y + 170, "execution plane: monC", COL_DIM);
    fb_text(x, y + 180, "capability broker", COL_DIM);
    fb_text(x, y + 190, "default deny", COL_DIM);
}

static void draw_taskbar(void) {
    fb_fill_rect(0, 744, 1024, 24, 0x0f172a);
    fb_rect(0, 744, 1024, 24, COL_BORDER);

    struct { int x; const char *label; } buttons[3] = {
        { 8, "TERMINAL" }, { 160, "HERMES" }, { 312, "SYSTEM" }
    };
    for (unsigned i = 0; i < 3; ++i) {
        fb_fill_rect(buttons[i].x, 747, 140, 18, 0x1e293b);
        fb_rect(buttons[i].x, 747, 140, 18, COL_BORDER);
        fb_text(buttons[i].x + 6, 751, buttons[i].label, COL_TEXT);
    }
    fb_text(820, 751, "CROW v0.6", COL_DIM);
}

static void draw_wallpaper(void) {
    fb_clear(COL_BG);
    fb_fill_rect(0, 0, 1024, 8, COL_TITLE);
    fb_text(16, 664, "SAMCROS GENESIS — graphical desktop", COL_TEXT);
    fb_text(16, 680, "monC-native agent runtime · capability broker · evidence log", COL_DIM);
    fb_text(16, 696, "type 'help' in the terminal, or 'hermes demo'", COL_DIM);
}

static void desktop_draw(void) {
    draw_wallpaper();
    for (unsigned i = 0; i < 3; ++i) {
        draw_window_frame(&wins[i]);
        switch (wins[i].kind) {
            case WIN_TERM: draw_terminal_body(&wins[i]); break;
            case WIN_HERMES: hermes_body(wins[i].x + 2, wins[i].y + 24, wins[i].w - 4, wins[i].h - 26); break;
            case WIN_SYS: draw_sys_body(&wins[i]); break;
        }
    }
    draw_taskbar();
}

/* ------------------------------------------------------------------ */
/* keyboard (PS/2, scancode set 1)                                      */
/* ------------------------------------------------------------------ */

static inline uint8_t inb_port(uint16_t port) {
    uint8_t v;
    __asm__ volatile ("inb %1, %0" : "=a"(v) : "Nd"(port));
    return v;
}

static int g_shift;
static int g_caps;

static const char unshift_tab[0x3A - 0x02 + 1] = {
    '1','2','3','4','5','6','7','8','9','0','-','=',0,0,
    'q','w','e','r','t','y','u','i','o','p','[',']',0,0,
    'a','s','d','f','g','h','j','k','l',';','\'','`',0,
    'z','x','c','v','b','n','m',',','.','/','0',0,0,0,' '
};

static const char shift_tab[0x3A - 0x02 + 1] = {
    '1','2','3','4','5','6','7','8','9','0','-','=',0,0,
    'q','w','e','r','t','y','u','i','o','p','[',']',0,0,
    'A','S','D','F','G','H','J','K','L',';','\'','`',0,
    'Z','X','C','V','B','N','M',',','.','/','0',0,0,0,' '
};

static int key_from_scancode(uint8_t sc) {
    int release = sc & 0x80u;
    sc &= 0x7Fu;

    if (release) {
        if (sc == 0x1D || sc == 0x2A || sc == 0x36) g_shift = 0;
        return 0;
    }
    switch (sc) {
        case 0x1D: case 0x2A: case 0x36: g_shift = 1; return 0;
        case 0x3A: g_caps = !g_caps; return 0;
        case 0x1C: return 13;   /* enter */
        case 0x0E: return 8;    /* backspace */
        case 0x0F: return 9;    /* tab */
        case 0x39: return ' ';
        case 0x48: return -20;  /* up */
        case 0x50: return -21;  /* down */
        case 0x4B: return -22;  /* left */
        case 0x4D: return -23;  /* right */
        default: break;
    }
    if (sc >= 0x02 && sc <= 0x39) {
        int idx = sc - 0x02;
        char c = (g_shift || g_caps) ? shift_tab[idx] : unshift_tab[idx];
        if (c >= 'a' && c <= 'z' && (g_shift || g_caps)) c = (char)(c - 'a' + 'A');
        return (unsigned char)c;
    }
    return 0;
}

static int kb_poll(void) {
    while ((inb_port(0x64) & 0x02u) != 0u) (void)inb_port(0x60);
    if ((inb_port(0x64) & 0x01u) == 0u) return 0;
    return key_from_scancode(inb_port(0x60));
}

/* ------------------------------------------------------------------ */
/* commands                                                            */
/* ------------------------------------------------------------------ */

static void heaptest_local(void) {
    enum { N = 8 };
    void *ptrs[N];
    uint32_t sizes[N] = {32, 64, 100, 200, 300, 400, 512, 700};
    int ok = 0;
    term_puts("HEAP TEST:\n");
    for (unsigned i = 0; i < N; ++i) { ptrs[i] = heap_alloc(&g_heap, sizes[i]); if (ptrs[i]) ++ok; }
    term_puts("  allocated "); 
    char buf[32];
    fmt_num(buf, sizeof(buf), (unsigned)ok);
    term_puts(buf);
    term_puts("/8\n");
    for (unsigned i = 0; i < N; ++i) heap_free(&g_heap, ptrs[i]);
    fmt_num(buf, sizeof(buf), heap_free_bytes(&g_heap));
    term_puts("  after free all: "); term_puts(buf);
    term_puts(" free / "); fmt_num(buf, sizeof(buf), heap_total_bytes(&g_heap)); term_puts(buf);
    term_puts(" bytes\n");
}

static void handle_command(const char *line) {
    char cmd[128];
    char buf[32];
    int n = 0;
    const char *p = line;
    while (*p && *p != ' ' && n < (int)sizeof(cmd) - 1) cmd[n++] = *p++;
    cmd[n] = '\0';
    while (*p == ' ') ++p;

    if (streq(cmd, "help")) {
        term_puts("help      about    profile   mem       pmm\n");
        term_puts("heap      heaptest monc      hermes    clear\n");
        term_puts("echo      caps     status   \n");
        term_puts("monc/hermes: type 'monc help' or 'hermes help'.\n");
    } else if (streq(cmd, "about")) {
        term_puts("SAMCROS GENESIS v0.5.0 — graphical desktop\n");
        term_puts("32-bit x86, Multiboot2, PMM + heap, monC agent runtime.\n");
    } else if (streq(cmd, "profile")) {
        term_puts("Active profile: GRAPHICAL DESKTOP\n");
    } else if (streq(cmd, "mem")) {
        term_puts("Memory map from Multiboot2, PMM frames and heap:\n");
        term_puts("  total frames: "); fmt_num(buf, sizeof(buf), (unsigned)g_pmm.frame_count); term_puts(buf);
        term_puts("  free frames:  "); fmt_num(buf, sizeof(buf), (unsigned)g_pmm.free_frames); term_puts(buf);
        term_puts("  heap: "); fmt_num(buf, sizeof(buf), heap_free_bytes(&g_heap));
        term_puts(" free / "); fmt_num(buf, sizeof(buf), heap_total_bytes(&g_heap)); term_puts(buf);
        term_puts(" bytes\n");
    } else if (streq(cmd, "pmm")) {
        term_puts("PMM: "); fmt_num(buf, sizeof(buf), (unsigned)g_pmm.frame_count);
        term_puts(" total, "); fmt_num(buf, sizeof(buf), (unsigned)g_pmm.free_frames);
        term_puts(" free\n");
    } else if (streq(cmd, "heap")) {
        term_puts("HEAP: "); fmt_num(buf, sizeof(buf), heap_free_bytes(&g_heap));
        term_puts(" free / "); fmt_num(buf, sizeof(buf), heap_total_bytes(&g_heap));
        term_puts(" bytes\n");
    } else if (streq(cmd, "heaptest")) {
        heaptest_local();
    } else if (streq(cmd, "caps")) {
        term_puts("Granted: mem.read heap.test screen.write log.write agent.step\n");
        term_puts("Denied:  fs.write kernel.panic net.* (default deny)\n");
    } else if (streq(cmd, "status")) {
        term_puts("monC status: "); 
        /* read back through a tiny static mirror is unnecessary; print runtime status via hermes */
        term_puts("see 'hermes status'\n");
    } else if (streq(cmd, "clear")) {
        memset_local(term_lines, 0, sizeof(term_lines));
        term_row = TERM_ROWS - 2;
        term_col = 0;
        term_puts("Terminal cleared.\n");
    } else if (streq(cmd, "echo")) {
        term_puts(p);
        term_puts("\n");
    } else if (streq(cmd, "monc") || starts_with(line, "monc ") ||
               streq(cmd, "hermes") || starts_with(line, "hermes ")) {
        if (!moncrt_dispatch(line))
            term_puts("Unknown monC/hermes command. Type 'monc help' or 'hermes help'.\n");
    } else {
        term_puts("Unknown command. Type 'help'.\n");
    }
}

static void term_submit(void) {
    char full[160];
    int n = 0;
    const char *prompt = "crow> ";
    for (const char *p = prompt; *p && n < (int)sizeof(full) - 1; ++p) full[n++] = *p;
    for (int i = 0; i < input_len && n < (int)sizeof(full) - 1; ++i) full[n++] = input[i];
    full[n] = '\0';

    /* append the entered line to the scrollback, then execute */
    term_col = 0;
    for (const char *p = full; *p; ++p) term_putc(*p);
    term_puts("\n");

    input[0] = '\0';
    input_len = 0;

    /* strip the prompt for dispatch */
    const char *arg = full;
    while (*arg == ' ') ++arg;
    handle_command(arg);

    term_puts("\n");
    term_row = TERM_ROWS - 2;
    term_col = 0;
}

static void handle_key(int key) {
    if (key == 13) { term_submit(); return; }
    if (key == 8) {
        if (input_len > 0) input[--input_len] = '\0';
        return;
    }
    if (key == 9) return;
    if (key > 0 && key < 128) {
        if (input_len < (int)sizeof(input) - 1) input[input_len++] = (char)key;
    }
}

/* ------------------------------------------------------------------ */
/* main loop                                                           */
/* ------------------------------------------------------------------ */

static void delay_loop(uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) __asm__ volatile ("nop");
}

void desktop_run(void) {
    memset_local(term_lines, 0, sizeof(term_lines));
    term_row = TERM_ROWS - 2;
    term_col = 0;

    wins[0] = (window_t){ 16, 16, 672, 620, 1, WIN_TERM, "CROW TERMINAL" };
    wins[1] = (window_t){ 704, 16, 304, 360, 0, WIN_HERMES, "HERMES" };
    wins[2] = (window_t){ 704, 392, 304, 244, 0, WIN_SYS, "SYSTEM" };

    moncrt_set_output(term_sink);
    moncrt_init();

    term_puts("SAMCROS GENESIS v0.5.0 — graphical desktop\n");
    term_puts("Terminal: 80x60 on the framebuffer. Type 'help' for commands.\n");
    term_puts("monC-native Hermes agent runtime: 'hermes demo' / 'hermes run full'.\n");
    term_puts("Type 'hermes status' for runtime state.\n\n");
    term_row = TERM_ROWS - 2;
    term_col = 0;

    serial_write("DESKTOP: framebuffer ready, terminal input from PS/2 keyboard.\n");

    int dirty = 1;
    for (;;) {
        int key = kb_poll();
        if (key) {
            handle_key(key);
            dirty = 1;
        }
        if (dirty) {
            desktop_draw();
            dirty = 0;
        }
        delay_loop(1500000u);
    }
}