#include <stdint.h>
#include "serial.h"

#define COM1 0x3F8u

static inline void outb(uint16_t port, uint8_t value) {
    __asm__ volatile ("outb %0, %1" : : "a"(value), "Nd"(port));
}

static inline uint8_t inb(uint16_t port) {
    uint8_t value;
    __asm__ volatile ("inb %1, %0" : "=a"(value) : "Nd"(port));
    return value;
}

void serial_init(void) {
    outb(COM1 + 1, 0x00);
    outb(COM1 + 3, 0x80);
    outb(COM1 + 0, 0x03);
    outb(COM1 + 1, 0x00);
    outb(COM1 + 3, 0x03);
    outb(COM1 + 2, 0xC7);
    outb(COM1 + 4, 0x0B);
}

void serial_putc(char c) {
    uint32_t timeout = 100000u;
    while ((inb(COM1 + 5) & 0x20u) == 0u && --timeout) { }
    if (timeout) outb(COM1, (uint8_t)c);
}

void serial_write(const char *s) {
    while (*s) {
        if (*s == '\n') serial_putc('\r');
        serial_putc(*s++);
    }
}

void serial_hex(uint32_t value) {
    static const char digits[] = "0123456789ABCDEF";
    serial_write("0x");
    for (int shift = 28; shift >= 0; shift -= 4) serial_putc(digits[(value >> shift) & 0xF]);
}

void serial_dec(uint32_t value) {
    char buf[11];
    unsigned n = 0;
    if (value == 0) { serial_putc('0'); return; }
    while (value && n < sizeof(buf)) { buf[n++] = (char)('0' + value % 10u); value /= 10u; }
    while (n) serial_putc(buf[--n]);
}

int serial_readline(char *buf, size_t cap) {
    size_t n = 0;
    if (!buf || cap == 0) return -1;
    for (;;) {
        while ((inb(COM1 + 5) & 0x01u) == 0u) { }
        char c = (char)inb(COM1);
        if (c == '\r' || c == '\n') {
            if (n == 0) { buf[0] = '\0'; return 0; }
            buf[n] = '\0';
            return (int)n;
        }
        if (c == '\b' || c == 127) { if (n) --n; continue; }
        if (c >= 32 && c < 127 && n + 1 < cap) buf[n++] = c;
    }
}