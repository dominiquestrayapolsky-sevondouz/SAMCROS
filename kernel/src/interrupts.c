#include <stdint.h>
#include "serial.h"
#include "interrupts.h"

#define IDT_ENTRIES 256u
#define IDT_GATE_FLAGS 0x8Eu /* present, ring 0, 32-bit interrupt gate */
#define KERNEL_CS 0x08u

struct idt_entry {
    uint16_t base_low;
    uint16_t selector;
    uint8_t zero;
    uint8_t flags;
    uint16_t base_high;
} __attribute__((packed));

struct idt_ptr {
    uint16_t limit;
    uint32_t base;
} __attribute__((packed));

struct gdt_entry {
    uint16_t limit_low;
    uint16_t base_low;
    uint8_t base_mid;
    uint8_t access;
    uint8_t gran;
    uint8_t base_high;
} __attribute__((packed));

struct gdt_ptr {
    uint16_t limit;
    uint32_t base;
} __attribute__((packed));

extern void *exception_table[48];

static struct idt_entry idt[IDT_ENTRIES];
static struct idt_ptr idtp;
static struct gdt_entry gdt[3] __attribute__((aligned(8)));
static struct gdt_ptr gdtp;

static volatile uint32_t ticks;

static inline void outb(uint16_t port, uint8_t value) {
    __asm__ volatile ("outb %0, %1" : : "a"(value), "Nd"(port));
}

static inline uint8_t inb(uint16_t port) {
    uint8_t value;
    __asm__ volatile ("inb %1, %0" : "=a"(value) : "Nd"(port));
    return value;
}

static void io_wait(void) {
    for (uint32_t i = 0; i < 100u; ++i) __asm__ volatile ("");
}

static void idt_set_gate(uint8_t vector, uint32_t base, uint16_t selector, uint8_t flags) {
    idt[vector].base_low = (uint16_t)(base & 0xFFFFu);
    idt[vector].selector = selector;
    idt[vector].zero = 0u;
    idt[vector].flags = flags;
    idt[vector].base_high = (uint16_t)((base >> 16) & 0xFFFFu);
}

static void gdt_set_entry(uint8_t index, uint32_t base, uint32_t limit, uint8_t access, uint8_t gran) {
    gdt[index].limit_low = (uint16_t)(limit & 0xFFFFu);
    gdt[index].base_low = (uint16_t)(base & 0xFFFFu);
    gdt[index].base_mid = (uint8_t)((base >> 16) & 0xFFu);
    gdt[index].access = access;
    gdt[index].gran = (uint8_t)((((limit >> 16) & 0x0Fu) | (gran & 0xF0u)));
    gdt[index].base_high = (uint8_t)((base >> 24) & 0xFFu);
}

void gdt_load(const void *ptr); /* assembly: lgdt + far jump + segment reload */

void gdt_init(void) {
    gdt[0] = (struct gdt_entry){0, 0, 0, 0, 0, 0};
    gdt_set_entry(1, 0, 0xFFFFFFFFu, 0x9Au, 0xCFu); /* kernel code, ring 0 */
    gdt_set_entry(2, 0, 0xFFFFFFFFu, 0x92u, 0xCFu); /* kernel data, ring 0 */

    gdtp.limit = (uint16_t)(sizeof(gdt) - 1u);
    gdtp.base = (uint32_t)(uintptr_t)gdt;

    gdt_load(&gdtp);
}

static void exception_handler(struct regs *r) {
    /* #BP and #OF are precise and safe to return from; they give the shell a
     * fault-recovery path without touching memory. Everything else is fatal. */
    if (r->int_no == 3) {
        serial_write("EXCEPTION #BP (breakpoint): handled, returning.\n");
        return;
    }
    if (r->int_no == 4) {
        serial_write("EXCEPTION #OF (overflow): handled, returning.\n");
        return;
    }

    serial_write("FATAL EXCEPTION ");
    serial_dec(r->int_no);
    serial_write(" eip=");
    serial_hex(r->eip);
    serial_write(" err=");
    serial_hex(r->err_code);
    serial_write("\n");
    for (;;) __asm__ volatile ("cli; hlt");
}

static void irq_handler(struct regs *r, int irq) {
    (void)r;
    if (irq == 0) ticks++; /* PIT channel 0, 100 Hz */
    outb(0x20, 0x20);                 /* EOI to master PIC */
    if (irq >= 8) outb(0xA1, 0x20);   /* EOI to slave PIC (if cascaded) */
}

void isr_handler(struct regs *r) {
    if (r->int_no < 32u) exception_handler(r);
    else irq_handler(r, (int)(r->int_no - 32u));
}

void interrupts_init(void) {
    uint32_t i;

    for (i = 0; i < IDT_ENTRIES; ++i)
        idt_set_gate((uint8_t)i, 0u, 0u, 0u);

    for (i = 0; i < 48u; ++i)
        idt_set_gate((uint8_t)i, (uint32_t)(uintptr_t)exception_table[i], KERNEL_CS, IDT_GATE_FLAGS);

    idtp.limit = (uint16_t)(sizeof(idt) - 1u);
    idtp.base = (uint32_t)(uintptr_t)idt;
    __asm__ volatile ("lidt %0" : : "m"(idtp) : "memory");

    /* Remap the PICs off the 0x00-0x1F and 0x20-0x2F spaces. */
    outb(0x20, 0x11); io_wait();
    outb(0xA0, 0x11); io_wait();
    outb(0x21, 0x20);
    outb(0xA1, 0x28);
    outb(0x21, 0x04); /* slave on IRQ2 */
    outb(0xA1, 0x02);
    outb(0x21, 0x01);
    outb(0xA1, 0x01);

    /* Mask everything, then unmask only the timer. */
    outb(0x21, 0xFF);
    outb(0xA1, 0xFF);
    outb(0x21, 0xFE);

    /* Program PIT channel 0 for 100 Hz (mode 0, binary). */
    outb(0x43, 0x36);
    outb(0x40, (uint8_t)(1193182u / 100u));
    outb(0x40, (uint8_t)((1193182u / 100u) >> 8));
}

uint32_t ticks_get(void) {
    return ticks;
}

void trigger_breakpoint(void) {
    __asm__ volatile ("int3");
}