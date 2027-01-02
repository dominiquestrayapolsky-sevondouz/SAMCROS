#ifndef SAMCROS_SERIAL_H
#define SAMCROS_SERIAL_H

#include <stdint.h>
#include <stddef.h>

void serial_init(void);
void serial_putc(char c);
void serial_write(const char *s);
void serial_hex(uint32_t value);
void serial_dec(uint32_t value);
int serial_readline(char *buf, size_t cap);

#endif