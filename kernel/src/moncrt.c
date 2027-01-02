#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>

#include "moncrt.h"
#include "gfx.h"
#include "serial.h"
#include "kernel_state.h"
#include "heap.h"
#include "pmm.h"

/* ------------------------------------------------------------------ */
/* string/format helpers (no libc in the kernel)                        */
/* ------------------------------------------------------------------ */

static size_t len_str(const char *s) { const char *p = s; while (*p) ++p; return (size_t)(p - s); }

static void copy_str(char *dst, size_t cap, const char *src) {
    size_t n = 0;
    if (!dst || cap == 0) return;
    while (src && *src && n + 1 < cap) dst[n++] = *src++;
    dst[n] = '\0';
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

static int contains(const char *haystack, const char *needle) {
    size_t n = len_str(needle);
    if (n == 0) return 1;
    for (const char *p = haystack; *p; ++p) {
        size_t i = 0;
        while (i < n && p[i] == needle[i]) ++i;
        if (i == n) return 1;
    }
    return 0;
}

static void memset_local(void *dst, int c, size_t n) {
    unsigned char *p = (unsigned char *)dst;
    while (n--) *p++ = (unsigned char)c;
}

/* fmt into buf: %s %c %u %d %x %X %p %%. Returns length written (truncated). */
static int fmt_buf(char *out, size_t cap, const char *fmt, va_list ap) {
    size_t o = 0;
    for (const char *p = fmt; *p && o + 1 < cap; ++p) {
        if (*p != '%') { out[o++] = *p; continue; }
        ++p;
        if (*p == '%') { if (o + 1 < cap) out[o++] = '%'; continue; }
        if (*p == 's') {
            const char *s = va_arg(ap, const char *);
            if (!s) s = "(null)";
            while (*s && o + 1 < cap) out[o++] = *s++;
            continue;
        }
        if (*p == 'c') { if (o + 1 < cap) out[o++] = (char)va_arg(ap, int); continue; }
        if (*p == 'd' || *p == 'i') {
            int32_t v = va_arg(ap, int);
            uint32_t u;
            if (v < 0) { if (o + 1 < cap) out[o++] = '-'; u = (uint32_t)(-(v + 1)) + 1u; }
            else u = (uint32_t)v;
            char tmp[12]; int n = 0;
            if (u == 0) tmp[n++] = '0';
            while (u && n < 12) { tmp[n++] = (char)('0' + u % 10u); u /= 10u; }
            while (n && o + 1 < cap) out[o++] = tmp[--n];
            continue;
        }
        if (*p == 'u') {
            uint32_t u = va_arg(ap, uint32_t);
            char tmp[12]; int n = 0;
            if (u == 0) tmp[n++] = '0';
            while (u && n < 12) { tmp[n++] = (char)('0' + u % 10u); u /= 10u; }
            while (n && o + 1 < cap) out[o++] = tmp[--n];
            continue;
        }
        if (*p == 'x' || *p == 'X') {
            uint32_t u = va_arg(ap, uint32_t);
            static const char d[] = "0123456789abcdef";
            if (*p == 'X') {
                static const char D[] = "0123456789ABCDEF";
                const char *digits = D;
                char tmp[16]; int n = 0;
                if (u == 0) tmp[n++] = '0';
                while (u && n < 16) { tmp[n++] = digits[u & 0xF]; u >>= 4; }
                while (n && o + 1 < cap) out[o++] = tmp[--n];
                (void)d;
            } else {
                char tmp[16]; int n = 0;
                if (u == 0) tmp[n++] = '0';
                while (u && n < 16) { tmp[n++] = d[u & 0xF]; u >>= 4; }
                while (n && o + 1 < cap) out[o++] = tmp[--n];
            }
            continue;
        }
        if (*p == 'p') {
            const void *ptr = va_arg(ap, const void *);
            if (o + 1 < cap) out[o++] = '0';
            if (o + 1 < cap) out[o++] = 'x';
            uintptr_t u = (uintptr_t)ptr;
            static const char d[] = "0123456789abcdef";
            char tmp[16]; int n = 0;
            if (u == 0) tmp[n++] = '0';
            while (u && n < 16) { tmp[n++] = d[u & 0xF]; u >>= 4; }
            while (n && o + 1 < cap) out[o++] = tmp[--n];
            continue;
        }
        if (*p) out[o++] = '%';
        if (*p) out[o++] = *p;
    }
    out[o] = '\0';
    return (int)o;
}

static monc_out_fn g_out;

void moncrt_set_output(monc_out_fn out) { g_out = out; }

static void out(const char *s) { if (g_out) g_out(s); }
static void out_char(char c) { if (g_out) { char b[2] = { c, '\0' }; g_out(b); } }

static void fmt_str(char *buf, size_t cap, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    fmt_buf(buf, cap, fmt, ap);
    va_end(ap);
}

static void outf(const char *fmt, ...) {
    char buf[256];
    va_list ap;
    va_start(ap, fmt);
    fmt_buf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    out(buf);
}

/* ------------------------------------------------------------------ */
/* monC root catalogue                                                 */
/* ------------------------------------------------------------------ */

typedef struct { char letter; const char *name; const char *meaning; } root_t;

static const root_t roots[] = {
    {'A', "Anchor", "sudo/debug/full authority marker; always subject to policy"},
    {'B', "Beer", "follow the current Point"},
    {'C', "Caps", "compile or encapsulate a validated operation"},
    {'D', "Don", "anchor for a chain-command"},
    {'E', "Evals", "create a summary/evaluation record"},
    {'F', "Floor", "activate/request system resources"},
    {'G', "Grow", "move to the Caps terminal"},
    {'H', "Honcho", "revise/encapsulate a mon into 9; ending provisional"},
    {'I', "Inca", "open architecture"},
    {'J', "Joint", "system information segment"},
    {'K', "Ket", "freeze/deprioritize GPU or visual jobs; backend not implemented"},
    {'L', "Lap", "list/adjust internally connected devices or session"},
    {'M', "Mark", "save [[...]] as a quick-action/flag"},
    {'N', "Nap", "schedule or sleep a job"},
    {'O', "Oh", "Point-to-explain with a 0-9 value"},
    {'P', "Point", "identify context, source, destination, or highlighted string"},
    {'Q', "Queue", "schedule Nap after a command/task and echo callback"},
    {'R', "Rinse", "remove tasks for a purpose-command / clean commands"},
    {'S', "Sort", "order files and Nap relationships"},
    {'T', "To", "assign compile commands to grouped Naps"},
    {'U', "Usb", "save state/log to USB after shutdown"},
    {'V', "Von", "end multiple Points in a log / verbose output"},
    {'W', "Word", "cross-scan Point with Joint/Evals/Queue structure"},
    {'X', "Xpt", "start experience log / connect network"},
    {'Y', "York", "remove unnecessary steps / Caps to Nap"},
    {'Z', "Zap", "save to USB session"}
};

#define ROOT_COUNT (sizeof(roots) / sizeof(roots[0]))

/* ------------------------------------------------------------------ */
/* parser: Point / Anchor / Caps                                       */
/* ------------------------------------------------------------------ */

typedef struct {
    char op[32];
    char target[64];
    char cap[32];
} caps_t;

typedef struct {
    char point[160];
    char anchor[8];
    int has_point;
    int has_anchor;
    caps_t caps[16];
    int cap_count;
} monc_program_t;

static const char *skip_ws(const char *s) {
    while (*s == ' ' || *s == '\t') ++s;
    return s;
}

static int read_quoted(const char **pp, char *out, size_t cap) {
    const char *p = skip_ws(*pp);
    if (*p != '"') return 0;
    ++p;
    size_t n = 0;
    while (*p && *p != '"' && n + 1 < cap) out[n++] = *p++;
    if (*p != '"') return 0;
    out[n] = '\0';
    *pp = p + 1;
    return 1;
}

static int eq_n(const char *a, const char *b, size_t n) {
    for (size_t i = 0; i < n; ++i) if (a[i] != b[i]) return 0;
    return 1;
}

static int read_keyed(const char **pp, const char *key, char *out, size_t cap) {
    const char *p = skip_ws(*pp);
    size_t klen = len_str(key);
    if (!eq_n(p, key, klen)) return 0;
    p = skip_ws(p + klen);
    if (*p != '=') return 0;
    ++p;
    return read_quoted(&p, out, cap);
}

static int parse_monc(const char *src, monc_program_t *prog) {
    if (!src || !prog) return -1;
    memset_local(prog, 0, sizeof(*prog));

    char line[320];
    size_t linelen = 0;
    int any = 0;

    for (const char *p = src; ; ++p) {
        char c = *p;
        if (c == '\n' || c == '\0') {
            line[linelen] = '\0';
            const char *s = line;
            while (*s == ' ' || *s == '\t') ++s;
            if (*s != '\0' && *s != '#') {
                any = 1;
                if (starts_with(s, "Point") && (s[5] == ' ' || s[5] == '\t')) {
                    s = skip_ws(s + 5);
                    if (!read_quoted(&s, prog->point, sizeof(prog->point))) return -1;
                    prog->has_point = 1;
                } else if (starts_with(s, "Anchor") && (s[6] == ' ' || s[6] == '\t')) {
                    s = skip_ws(s + 6);
                    size_t n = 0;
                    while (s[n] && s[n] != ' ' && s[n] != '\t') ++n;
                    if (n + 1 >= sizeof(prog->anchor)) return -1;
                    for (size_t i = 0; i < n; ++i) prog->anchor[i] = s[i];
                    prog->anchor[n] = '\0';
                    prog->has_anchor = 1;
                } else if (starts_with(s, "Caps") && (s[4] == ' ' || s[4] == '\t')) {
                    if (prog->cap_count >= 16) return -1;
                    const char *q = skip_ws(s + 4);
                    caps_t *cap = &prog->caps[prog->cap_count];
                    if (!read_quoted(&q, cap->op, sizeof(cap->op))) return -1;
                    if (!read_keyed(&q, "target", cap->target, sizeof(cap->target))) return -1;
                    if (!read_keyed(&q, "capability", cap->cap, sizeof(cap->cap))) return -1;
                    ++prog->cap_count;
                } else {
                    return -1;
                }
            }
            linelen = 0;
            if (c == '\0') break;
        } else {
            if (linelen + 1 < sizeof(line)) line[linelen++] = c;
        }
    }
    return any ? 0 : -1;
}

static void add_cap(monc_program_t *prog, const char *op, const char *target, const char *cap) {
    if (prog->cap_count >= 16) return;
    caps_t *c = &prog->caps[prog->cap_count];
    copy_str(c->op, sizeof(c->op), op);
    copy_str(c->target, sizeof(c->target), target);
    copy_str(c->cap, sizeof(c->cap), cap);
    ++prog->cap_count;
}

/* ------------------------------------------------------------------ */
/* capability broker: default deny, explicit grants only                */
/* ------------------------------------------------------------------ */

static const char *const granted_caps[] = {
    "mem.read", "heap.test", "screen.write", "log.write", "agent.step"
};

static int capability_granted(const char *cap) {
    if (!cap) return 0;
    for (size_t i = 0; i < sizeof(granted_caps) / sizeof(granted_caps[0]); ++i)
        if (streq(granted_caps[i], cap)) return 1;
    return 0;
}

/* ------------------------------------------------------------------ */
/* agent state                                                         */
/* ------------------------------------------------------------------ */

static int g_steps;
static int g_steps_limit;
static char g_status[96];
static char g_log[24][96];
static int g_log_count;

static void set_status(const char *s) { copy_str(g_status, sizeof(g_status), s); }

static void log_line(const char *fmt, ...) {
    char buf[96];
    va_list ap;
    va_start(ap, fmt);
    fmt_buf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (g_log_count < 24) {
        copy_str(g_log[g_log_count], sizeof(g_log[0]), buf);
        ++g_log_count;
    } else {
        for (int i = 1; i < 24; ++i) copy_str(g_log[i - 1], sizeof(g_log[0]), g_log[i]);
        copy_str(g_log[23], sizeof(g_log[0]), buf);
    }
}

static void hermes_note(const char *text) { log_line("%s", text ? text : ""); }

/* ------------------------------------------------------------------ */
/* tools: the only operations the runtime may dispatch                 */
/* ------------------------------------------------------------------ */

static void heap_self_test(void) {
    enum { N = 8 };
    void *ptrs[N];
    uint32_t sizes[N] = {32, 64, 100, 200, 300, 400, 512, 700};
    int ok = 0;
    for (unsigned i = 0; i < N; ++i) { ptrs[i] = heap_alloc(&g_heap, sizes[i]); if (ptrs[i]) ++ok; }
    for (unsigned i = 0; i < N; ++i) heap_free(&g_heap, ptrs[i]);
    uint32_t after = heap_free_bytes(&g_heap);
    outf("heap.test: %d/%d blocks, free %u/%u bytes, reclaim %s\n",
         ok, N, after, heap_total_bytes(&g_heap),
         (after == heap_total_bytes(&g_heap)) ? "FULL" : "LEAK");
}

static int tool_execute(const char *op, const char *target) {
    if (streq(op, "mem.info")) {
        outf("mem.info: %u MiB total (%u frames), %u MiB free (%u frames)\n",
             (unsigned)((g_pmm.frame_count * PMM_FRAME_SIZE) / (1024u * 1024u)),
             (unsigned)g_pmm.frame_count,
             (unsigned)((g_pmm.free_frames * PMM_FRAME_SIZE) / (1024u * 1024u)),
             (unsigned)g_pmm.free_frames);
        return 1;
    }
    if (streq(op, "pmm.info")) {
        outf("pmm.info: %u frames in use, %u free\n",
             (unsigned)(g_pmm.frame_count - g_pmm.free_frames), (unsigned)g_pmm.free_frames);
        return 1;
    }
    if (streq(op, "heap.info")) {
        if (!g_heap_ready) { out("heap.info: heap not initialized\n"); return 0; }
        outf("heap.info: %u free / %u total bytes\n",
             heap_free_bytes(&g_heap), heap_total_bytes(&g_heap));
        return 1;
    }
    if (streq(op, "heap.test")) { heap_self_test(); return 1; }
    if (streq(op, "agent.status")) {
        outf("agent.status: %d/%d steps, status '%s'\n", g_steps, g_steps_limit, g_status);
        return 1;
    }
    if (streq(op, "screen.info")) {
        if (g_fb.available) outf("screen.info: %ux%ux%d framebuffer at 0x%lx\n",
             (unsigned)g_fb.width, (unsigned)g_fb.height, (unsigned)g_fb.bpp,
             (unsigned long)(uintptr_t)g_fb.base);
        else out("screen.info: no framebuffer (text profile)\n");
        return 1;
    }
    if (streq(op, "log.append")) {
        hermes_note(target);
        outf("log.append: recorded '%s'\n", target);
        return 1;
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* agent loop                                                          */
/* ------------------------------------------------------------------ */

static int run_program(monc_program_t *prog) {
    if (!prog->has_point) { out("monC: REJECT — missing Point.\n"); set_status("rejected"); return 0; }
    if (!prog->has_anchor) { out("monC: REJECT — missing Anchor.\n"); set_status("rejected"); return 0; }

    if (streq(prog->anchor, "<0")) {
        out("monC: REJECT (<0). Safe base; no operation proceeds.\n");
        set_status("rejected (<0)");
        log_line("REJECT <0: %s", prog->point);
        return 0;
    }
    if (streq(prog->anchor, "=5")) {
        out("monC: REFLECT (=5). Hold for evidence; no operation proceeds.\n");
        set_status("held (=5)");
        log_line("REFLECT =5: %s", prog->point);
        return 0;
    }
    if (!streq(prog->anchor, ">1")) {
        outf("monC: REJECT — unsupported/ambiguous Anchor '%s'.\n", prog->anchor);
        set_status("rejected (anchor)");
        return 0;
    }

    g_steps = 0;
    g_steps_limit = 16;
    set_status("running");
    outf("monC: STRUCTURE VALIDATED (>1). Point: \"%s\"\n", prog->point);
    out("monC: capability broker: default deny; executing plan...\n");
    log_line("PLAN >1: %s", prog->point);

    for (int i = 0; i < prog->cap_count; ++i) {
        const caps_t *cap = &prog->caps[i];
        if (g_steps >= g_steps_limit) {
            out("monC: BUDGET EXHAUSTED — plan halted.\n");
            set_status("budget exhausted");
            log_line("BUDGET halt at step %d", g_steps);
            return 0;
        }
        if (!capability_granted(cap->cap)) {
            outf("monC: DENIED '%s' requires capability '%s' (not granted).\n", cap->op, cap->cap);
            set_status("denied");
            log_line("DENIED %s (%s)", cap->op, cap->cap);
            return 0;
        }
        ++g_steps;
        log_line("STEP %d %s [%s]", g_steps, cap->op, cap->cap);
        if (!tool_execute(cap->op, cap->target)) {
            outf("monC: DENIED unknown tool '%s' (fail closed).\n", cap->op);
            set_status("denied (unknown tool)");
            log_line("DENIED unknown tool %s", cap->op);
            return 0;
        }
    }

    set_status("complete");
    outf("monC: DONE — %d operation(s), %d evidence record(s).\n", g_steps, g_steps);
    return 1;
}

/* ------------------------------------------------------------------ */
/* UI: HERMES window body                                              */
/* ------------------------------------------------------------------ */

static void draw_clipped(int x, int y, const char *s, uint32_t color, int max_chars) {
    char buf[128];
    int n = 0;
    if (max_chars > 120) max_chars = 120;
    while (s[n] && n < max_chars) { buf[n] = s[n]; ++n; }
    buf[n] = '\0';
    fb_text(x, y, buf, color);
}

void hermes_body(int x, int y, int w, int h) {
    (void)h;
    int cols = (int)w / 8 - 2;
    if (cols > 60) cols = 60;

    fb_text(x, y, "HERMES RUNTIME", 0x22d3ee);
    draw_clipped(x, y + 10, g_status, 0x9fe8c9, cols);

    fb_text(x, y + 22, "steps", 0x7b8aa0);
    fb_text(x + 34, y + 22, "limit", 0x7b8aa0);
    fb_text(x + 74, y + 22, "evidence", 0x7b8aa0);

    char buf[24];
    fmt_str(buf, sizeof(buf), "%d", g_steps);
    fb_text(x + 34, y + 30, buf, 0xe5e7eb);
    fmt_str(buf, sizeof(buf), "%d", g_steps_limit);
    fb_text(x + 74, y + 30, buf, 0xe5e7eb);
    fmt_str(buf, sizeof(buf), "%d", g_steps);
    fb_text(x + 110, y + 30, buf, 0xe5e7eb);

    int start = g_log_count - 18;
    if (start < 0) start = 0;
    for (int i = start; i < g_log_count; ++i) {
        uint32_t color = contains(g_log[i], "DENIED") || contains(g_log[i], "REJECT")
                             ? 0xf87171 : 0x9fe8c9;
        if (contains(g_log[i], "BUDGET")) color = 0xfacc15;
        draw_clipped(x, y + 46 + (i - start) * 8, g_log[i], color, cols);
    }
    if (g_log_count == 0)
        draw_clipped(x, y + 46, "(no events yet)", 0x7b8aa0, cols);
}

/* ------------------------------------------------------------------ */
/* commands                                                            */
/* ------------------------------------------------------------------ */

static void monc_help(void) {
    out("monC — native language interface\n");
    out("  monc help\n  monc list\n  monc roots\n");
    out("  monc info A        describe one root (A-Z)\n");
    out("  monc demo          show safe anchor ternary outcomes\n");
    out("  monc check EXPR    check Point/Anchor structure\n");
    out("  monc run <name>    execute a named agent plan\n");
    out("  monc ingest        read a monC program from COM1 until '.'\n");
    out("  monc status        agent status\n");
    out("Names: probe, selftest, deny, full.\n");
    out("Inspection is not authorization; execution requires a granted capability.\n");
}

static void monc_list(void) {
    for (size_t i = 0; i < ROOT_COUNT; ++i) {
        out_char(roots[i].letter); out("  ");
        out(roots[i].name); out(" — "); out(roots[i].meaning); out("\n");
    }
}

static void monc_roots_compact(void) {
    out("A Anchor  B Beer  C Caps  D Don  E Evals  F Floor  G Grow  H Honcho\n");
    out("I Inca    J Joint  K Ket   L Lap   M Mark   N Nap    O Oh     P Point\n");
    out("Q Queue   R Rinse  S Sort  T To    U Usb    V Von    W Word   X Xpt\n");
    out("Y York    Z Zap\n");
}

static void monc_info(char letter) {
    if (letter >= 'a' && letter <= 'z') letter = (char)(letter - 'a' + 'A');
    for (size_t i = 0; i < ROOT_COUNT; ++i) {
        if (roots[i].letter == letter) {
            out_char(letter); out(" — "); out(roots[i].name); out("\n");
            out(roots[i].meaning); out("\n");
            return;
        }
    }
    out("monC: specify one root letter A-Z.\n");
}

static void monc_check(const char *expr) {
    if (!contains(expr, "Point") || !contains(expr, "Anchor")) {
        out("monC: REJECT — expression needs Point and Anchor.\n");
        return;
    }
    if (contains(expr, "Anchor<0") || contains(expr, "Anchor <0"))
        out("monC: REJECT (<0). Safe base; no operation proceeds.\n");
    else if (contains(expr, "Anchor=5") || contains(expr, "Anchor =5"))
        out("monC: REFLECT (=5). Hold for evidence; no operation proceeds.\n");
    else if (contains(expr, "Anchor>1") || contains(expr, "Anchor >1"))
        out("monC: STRUCTURE VALIDATED (>1). Not capability authorization.\n");
    else
        out("monC: REJECT — unsupported or ambiguous Anchor syntax.\n");
}

static void monc_demo(void) {
    out("Demo source: Point>Anchor>1\n"); monc_check("Point>Anchor>1");
    out("Demo source: Point>Anchor=5\n"); monc_check("Point>Anchor=5");
    out("Demo source: Point>Anchor<0\n"); monc_check("Point>Anchor<0");
}

static void run_named(const char *name) {
    monc_program_t prog;
    memset_local(&prog, 0, sizeof(prog));
    prog.anchor[0] = '>'; prog.anchor[1] = '1'; prog.anchor[2] = '\0';
    prog.has_anchor = 1;

    if (streq(name, "probe")) {
        copy_str(prog.point, sizeof(prog.point), "inspect memory and heap");
        add_cap(&prog, "mem.info", "*", "mem.read");
        add_cap(&prog, "pmm.info", "*", "mem.read");
        add_cap(&prog, "heap.info", "*", "mem.read");
    } else if (streq(name, "selftest")) {
        copy_str(prog.point, sizeof(prog.point), "run heap self-test and report agent status");
        add_cap(&prog, "heap.test", "*", "heap.test");
        add_cap(&prog, "agent.status", "*", "agent.step");
    } else if (streq(name, "deny")) {
        copy_str(prog.point, sizeof(prog.point), "attempt a filesystem write that is not granted");
        add_cap(&prog, "fs.write", "/etc/passwd", "fs.write");
    } else if (streq(name, "full")) {
        copy_str(prog.point, sizeof(prog.point), "full verified probe with heap self-test");
        add_cap(&prog, "mem.info", "*", "mem.read");
        add_cap(&prog, "heap.test", "*", "heap.test");
        add_cap(&prog, "screen.info", "*", "screen.write");
        add_cap(&prog, "agent.status", "*", "agent.step");
    } else {
        outf("monC: unknown plan '%s' (try probe, selftest, deny, full).\n", name);
        return;
    }
    run_program(&prog);
}

int moncrt_dispatch(const char *line) {
    if (!line) return 0;
    if (!starts_with(line, "monc") && !starts_with(line, "hermes")) return 0;

    if (starts_with(line, "monc")) {
        if (streq(line, "monc") || streq(line, "monc help")) monc_help();
        else if (streq(line, "monc list")) monc_list();
        else if (streq(line, "monc roots")) monc_roots_compact();
        else if (starts_with(line, "monc info ") && line[9] != '\0') monc_info(line[9]);
        else if (streq(line, "monc demo")) monc_demo();
        else if (starts_with(line, "monc check ")) monc_check(line + 11);
        else if (starts_with(line, "monc run ")) run_named(line + 9);
        else if (streq(line, "monc status")) outf("monC status: %s (%d/%d steps)\n", g_status, g_steps, g_steps_limit);
        else if (streq(line, "monc ingest")) moncrt_ingest_serial();
        else out("monC: unknown subcommand. Type 'monc help'.\n");
        return 1;
    }

    if (starts_with(line, "hermes")) {
        if (streq(line, "hermes") || streq(line, "hermes help")) {
            out("HERMES — monC-native agent runtime inside CROWN\n");
            out("  hermes demo        run the built-in demo plan\n");
            out("  hermes run <name>  probe | selftest | deny | full\n");
            out("  hermes status      runtime status\n");
            out("  hermes ingest      read a monC program from COM1 until '.'\n");
            out("The model/planner is external; the execution plane is monC here.\n");
        } else if (streq(line, "hermes demo")) {
            monc_program_t prog;
            memset_local(&prog, 0, sizeof(prog));
            prog.has_anchor = 1;
            copy_str(prog.anchor, sizeof(prog.anchor), ">1");
            copy_str(prog.point, sizeof(prog.point), "verify memory, heap and framebuffer");
            add_cap(&prog, "mem.info", "*", "mem.read");
            add_cap(&prog, "heap.test", "*", "heap.test");
            add_cap(&prog, "screen.info", "*", "screen.write");
            add_cap(&prog, "agent.status", "*", "agent.step");
            run_program(&prog);
        } else if (starts_with(line, "hermes run ")) {
            run_named(line + 10);
        } else if (streq(line, "hermes status")) {
            outf("HERMES status: %s, %d/%d steps\n", g_status, g_steps, g_steps_limit);
        } else if (streq(line, "hermes ingest")) {
            moncrt_ingest_serial();
        } else {
            out("hermes: unknown subcommand. Type 'hermes help'.\n");
        }
        return 1;
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* serial ingestion: multi-line monC program terminated by '.'         */
/* ------------------------------------------------------------------ */

void moncrt_ingest_serial(void) {
    char line[256];
    char src[2048];
    size_t src_len = 0;
    int reading = 0;

    out("monC ingest: send program lines, '.' on its own line to execute.\n");
    for (;;) {
        int n = serial_readline(line, sizeof(line));
        if (n < 0) { out("monC ingest: timeout/abort.\n"); return; }
        if (n == 1 && line[0] == '.') break;
        if (reading && src_len + (size_t)n + 1 < sizeof(src)) {
            for (int i = 0; i < n; ++i) src[src_len++] = line[i];
            src[src_len++] = '\n';
        }
        reading = 1;
    }
    src[src_len] = '\0';
    if (!reading) { out("monC ingest: empty.\n"); return; }

    monc_program_t prog;
    if (parse_monc(src, &prog) != 0) {
        out("monC: SYNTAX ERROR — program not executed.\n");
        set_status("syntax error");
        return;
    }
    run_program(&prog);
}

void moncrt_init(void) {
    set_status("idle");
    log_line("runtime ready; broker default-deny");
}