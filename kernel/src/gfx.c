#include <stdint.h>
#include <stddef.h>
#include "gfx.h"
#include "font8x8.h"
#include "serial.h"
#include "vga_mode.h"

#define MULTIBOOT_TAG_TYPE_FRAMEBUFFER 8u

struct multiboot_colour {
    uint32_t red;
    uint32_t green;
    uint32_t blue;
};

struct multiboot_tag_framebuffer {
    uint32_t type;
    uint32_t size;
    uint64_t addr;
    uint32_t pitch;
    uint32_t width;
    uint32_t height;
    uint8_t bpp;
    uint8_t fb_type; /* 0 palette, 1 direct RGB, 2 EGA text */
    uint8_t reserved;
} __attribute__((packed));

fb_t g_fb;

extern int vga_set_mode(uint16_t mode);

static int fb_init_bios_vga(void) {
    serial_write("FB: no direct multiboot framebuffer; trying BIOS 640x480x16\n");
    if (vga_set_mode(0x112) != 0) {
        serial_write("FB: BIOS mode 0x112 rejected\n");
        return -1;
    }
    g_fb.base = (uint8_t *)(uintptr_t)0xA0000u;
    g_fb.width = 640;
    g_fb.height = 480;
    g_fb.pitch = 640;
    g_fb.bpp = 16;
    g_fb.available = 1;
    serial_write("FB: BIOS 640x480x16 ready\n");
    return 0;
}

int fb_init(const struct multiboot_info *mbi) {
    serial_write("FB: enter\n");
    if (!mbi || mbi->total_size < 16u) {
        serial_write("FB: bad multiboot info\n");
        return -1;
    }

    const uint8_t *base = (const uint8_t *)mbi;
    uint32_t offset = 8u;
    while (offset + sizeof(struct multiboot_tag) <= mbi->total_size) {
        const struct multiboot_tag *tag = (const struct multiboot_tag *)(base + offset);
        if (tag->size < 8u || offset + tag->size > mbi->total_size) break;
        if (tag->type == MULTIBOOT_TAG_TYPE_END) break;
        if (tag->type == MULTIBOOT_TAG_TYPE_FRAMEBUFFER && tag->size >= 32u) {
            const struct multiboot_tag_framebuffer *fb =
                (const struct multiboot_tag_framebuffer *)tag;
            serial_write("FB: tag bpp="); serial_dec(fb->bpp);
            serial_write(" type="); serial_dec(fb->fb_type);
            serial_write(" pitch="); serial_dec(fb->pitch);
            serial_write(" w="); serial_dec(fb->width);
            serial_write(" h="); serial_dec(fb->height);
            serial_write(" size="); serial_dec(tag->size);
            serial_write(" addr="); serial_hex((uint32_t)fb->addr);
            serial_write("\n");
            if (fb->fb_type != 1u) { serial_write("FB: not a direct RGB framebuffer\n"); return -1; }
            if (fb->bpp != 15u && fb->bpp != 16u && fb->bpp != 24u && fb->bpp != 32u) {
                serial_write("FB: bad bpp\n");
                return -1;
            }
            if (fb->width == 0 || fb->height == 0) { serial_write("FB: bad size\n"); return -1; }
            if (fb->pitch < fb->width * (fb->bpp / 8u)) { serial_write("FB: bad pitch\n"); return -1; }

            g_fb.base = (uint8_t *)(uintptr_t)fb->addr;
            g_fb.width = fb->width;
            g_fb.height = fb->height;
            g_fb.pitch = fb->pitch;
            g_fb.bpp = fb->bpp;
            g_fb.available = 1;
            return 0;
        }
        offset = (offset + tag->size + 7u) & ~7u;
    }
    serial_write("FB DEBUG: no framebuffer tag; tags:\n");
    offset = 8u;
    while (offset + sizeof(struct multiboot_tag) <= mbi->total_size) {
        const struct multiboot_tag *tag = (const struct multiboot_tag *)(base + offset);
        if (tag->size < 8u || offset + tag->size > mbi->total_size) break;
        serial_write("  type="); serial_hex(tag->type);
        serial_write(" size="); serial_dec(tag->size);
        serial_write("\n");
        if (tag->type == MULTIBOOT_TAG_TYPE_END) break;
        offset = (offset + tag->size + 7u) & ~7u;
    }
    return fb_init_bios_vga();
}

void fb_shutdown(void) {
    g_fb.available = 0;
    g_fb.base = 0;
}

static inline uint8_t *row_ptr(int y) {
    return g_fb.base + (uint32_t)y * g_fb.pitch;
}

void fb_pixel(int x, int y, uint32_t rgb) {
    if (!g_fb.available || x < 0 || y < 0 ||
        x >= (int)g_fb.width || y >= (int)g_fb.height) return;

    uint8_t *dst = row_ptr(y) + (uint32_t)x * (g_fb.bpp / 8u);
    switch (g_fb.bpp) {
        case 32:
            *(uint32_t *)dst = rgb;
            break;
        case 24:
            dst[0] = (uint8_t)(rgb & 0xFFu);          /* blue */
            dst[1] = (uint8_t)((rgb >> 8) & 0xFFu);   /* green */
            dst[2] = (uint8_t)((rgb >> 16) & 0xFFu);  /* red */
            break;
        case 16:
            *(uint16_t *)dst = (uint16_t)((((rgb >> 19) & 0x1Fu) << 11) | (((rgb >> 10) & 0x3Fu) << 5) | ((rgb >> 3) & 0x1Fu));
            break;
        default:
            dst[0] = (uint8_t)(rgb & 0xFFu);
            break;
    }
}

void fb_clear(uint32_t rgb) {
    if (!g_fb.available) return;
    uint32_t n = (uint32_t)g_fb.width * g_fb.height;
    uint8_t *dst = g_fb.base;
    if (g_fb.bpp == 32) {
        for (uint32_t i = 0; i < n; ++i) *(uint32_t *)(dst + i * 4u) = rgb;
    } else if (g_fb.bpp == 16) {
        for (uint32_t i = 0; i < n; ++i) *(uint16_t *)(dst + i * 2u) =
            (uint16_t)((((rgb >> 19) & 0x1Fu) << 11) | (((rgb >> 10) & 0x3Fu) << 5) | ((rgb >> 3) & 0x1Fu));
    } else {
        for (uint32_t i = 0; i < n; ++i) dst[i * (g_fb.bpp / 8u)] = (uint8_t)(rgb & 0xFFu);
    }
}

void fb_fill_rect(int x, int y, int w, int h, uint32_t rgb) {
    if (!g_fb.available || w <= 0 || h <= 0) return;
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > (int)g_fb.width) w = (int)g_fb.width - x;
    if (y + h > (int)g_fb.height) h = (int)g_fb.height - y;
    if (w <= 0 || h <= 0) return;

    for (int yy = 0; yy < h; ++yy) {
        uint8_t *dst = row_ptr(y + yy) + (uint32_t)x * (g_fb.bpp / 8u);
        for (int xx = 0; xx < w; ++xx) {
            uint8_t *p = dst + (uint32_t)xx * (g_fb.bpp / 8u);
            if (g_fb.bpp == 32) *(uint32_t *)p = rgb;
            else if (g_fb.bpp == 24) { p[0] = (uint8_t)(rgb & 0xFFu); p[1] = (uint8_t)((rgb >> 8) & 0xFFu); p[2] = (uint8_t)((rgb >> 16) & 0xFFu); }
            else if (g_fb.bpp == 16) *(uint16_t *)p = (uint16_t)((((rgb >> 19) & 0x1Fu) << 11) | (((rgb >> 10) & 0x3Fu) << 5) | ((rgb >> 3) & 0x1Fu));
            else p[0] = (uint8_t)(rgb & 0xFFu);
        }
    }
}

void fb_rect(int x, int y, int w, int h, uint32_t rgb) {
    if (!g_fb.available || w < 2 || h < 2) return;
    fb_fill_rect(x, y, w, 1, rgb);
    fb_fill_rect(x, y + h - 1, w, 1, rgb);
    fb_fill_rect(x, y, 1, h, rgb);
    fb_fill_rect(x + w - 1, y, 1, h, rgb);
}

static void draw_char(int x, int y, char ch, uint32_t rgb, int scale) {
    if (scale < 1) scale = 1;
    if (ch < 0x20 || ch > 0x7E) ch = '?';
    const uint8_t *glyph = font8x8[ch - 0x20];
    for (int row = 0; row < 8; ++row) {
        uint8_t bits = glyph[row];
        for (int col = 0; col < 8; ++col) {
            if (bits & (0x80u >> col)) {
                fb_fill_rect(x + col * scale, y + row * scale, scale, scale, rgb);
            }
        }
    }
}

void fb_text_scale(int x, int y, const char *s, uint32_t rgb, int scale) {
    if (!g_fb.available || scale < 1) return;
    int start = x;
    while (*s) {
        if (*s == '\n') { y += 8 * scale; x = start; }
        else if (*s == '\r') { /* ignore */ }
        else draw_char(x, y, *s, rgb, scale);
        x += 8 * scale;
        ++s;
    }
}

void fb_text(int x, int y, const char *s, uint32_t rgb) {
    fb_text_scale(x, y, s, rgb, 1);
}

int fb_width(void) { return (int)g_fb.width; }
int fb_height(void) { return (int)g_fb.height; }