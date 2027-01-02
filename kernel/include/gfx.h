#ifndef SAMCROS_GFX_H
#define SAMCROS_GFX_H

#include <stdint.h>
#include "multiboot2.h"

typedef struct {
    uint8_t *base;
    uint32_t width;
    uint32_t height;
    uint32_t pitch;
    uint32_t bpp;
    int available;
} fb_t;

extern fb_t g_fb;

/* 0x00RRGGBB */
#define RGB(r, g, b) (((uint32_t)(r) << 16) | ((uint32_t)(g) << 8) | (uint32_t)(b))

int fb_init(const struct multiboot_info *mbi);
void fb_shutdown(void);

void fb_clear(uint32_t rgb);
void fb_pixel(int x, int y, uint32_t rgb);
void fb_fill_rect(int x, int y, int w, int h, uint32_t rgb);
void fb_rect(int x, int y, int w, int h, uint32_t rgb);

/* 8x8 font, optional integer scale. */
void fb_text(int x, int y, const char *s, uint32_t rgb);
void fb_text_scale(int x, int y, const char *s, uint32_t rgb, int scale);

int fb_width(void);
int fb_height(void);

#endif