#ifndef SAMCROS_INTERRUPTS_H
#define SAMCROS_INTERRUPTS_H

#include <stdint.h>

/* x86 interrupt frame built by the assembly stubs.
 * Layout (lowest address first): EDI ESI EBP ESP EBX EDX ECX EAX,
 * then the interrupt number, the error-code slot (zero for IRQs),
 * then the CPU frame saved by the CPU (EIP, CS, EFLAGS).
 */
struct regs {
    uint32_t edi, esi, ebp, esp_dummy, ebx, edx, ecx, eax;
    uint32_t int_no, err_code;
    uint32_t eip, cs, eflags;
};

void gdt_init(void);
void interrupts_init(void);
uint32_t ticks_get(void);
void trigger_breakpoint(void);

#endif