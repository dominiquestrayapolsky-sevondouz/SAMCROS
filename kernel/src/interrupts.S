.section .text
.global gdt_load
.type gdt_load, @function
gdt_load:
    mov 4(%esp), %eax
    lgdt (%eax)
    ljmp $0x08, $1f
1:
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %fs
    mov %ax, %gs
    mov %ax, %ss
    ret
.size gdt_load, . - gdt_load

.macro ISR_NUM num
    .global isr\num
    .type isr\num, @function
isr\num:
    cli
    pushl $0
    pushl $\num
    jmp isr_common
    .size isr\num, . - isr\num
.endm

ISR_NUM 0
ISR_NUM 1
ISR_NUM 2
ISR_NUM 3
ISR_NUM 4
ISR_NUM 5
ISR_NUM 6
ISR_NUM 7
ISR_NUM 8
ISR_NUM 9
ISR_NUM 10
ISR_NUM 11
ISR_NUM 12
ISR_NUM 13
ISR_NUM 14
ISR_NUM 15
ISR_NUM 16
ISR_NUM 17
ISR_NUM 18
ISR_NUM 19
ISR_NUM 20
ISR_NUM 21
ISR_NUM 22
ISR_NUM 23
ISR_NUM 24
ISR_NUM 25
ISR_NUM 26
ISR_NUM 27
ISR_NUM 28
ISR_NUM 29
ISR_NUM 30
ISR_NUM 31
ISR_NUM 32
ISR_NUM 33
ISR_NUM 34
ISR_NUM 35
ISR_NUM 36
ISR_NUM 37
ISR_NUM 38
ISR_NUM 39
ISR_NUM 40
ISR_NUM 41
ISR_NUM 42
ISR_NUM 43
ISR_NUM 44
ISR_NUM 45
ISR_NUM 46
ISR_NUM 47

.type isr_common, @function
isr_common:
    pusha
    mov %esp, %eax
    push %eax
    call isr_handler
    add $4, %esp
    popa
    add $8, %esp
    iret
.size isr_common, . - isr_common

.section .rodata
.align 8
.global exception_table
.type exception_table, @object
exception_table:
    .long isr0,  isr1,  isr2,  isr3,  isr4,  isr5,  isr6,  isr7
    .long isr8,  isr9,  isr10, isr11, isr12, isr13, isr14, isr15
    .long isr16, isr17, isr18, isr19, isr20, isr21, isr22, isr23
    .long isr24, isr25, isr26, isr27, isr28, isr29, isr30, isr31
    .long isr32, isr33, isr34, isr35, isr36, isr37, isr38, isr39
    .long isr40, isr41, isr42, isr43, isr44, isr45, isr46, isr47
