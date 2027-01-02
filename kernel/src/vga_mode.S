.section .bss
.align 4
.global l_esp_save
l_esp_save:
.align 2
.global l_mode_save
l_mode_save:

.section .text
.global vga_set_mode
.type vga_set_mode, @function
vga_set_mode:
    pushal
    mov %esp, %ebp
    movl 36(%ebp), %eax
    movl %eax, l_mode_save
    movl %esp, l_esp_save

    cli
    movl %cr0, %eax
    andl $~1, %eax
    movl %eax, %cr0

    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %fs
    movw %ax, %gs
    movw %ax, %ss
    movl $0x9F000, %esp

    movl $0x4F02, %eax
    movl l_mode_save, %ebx
    xorl %ecx, %ecx
    xorl %edx, %edx
    int $0x10

    cmpl $0x4F02, %eax
    je 1f
    movl $1, %eax
    jmp 2f
1:
    movl $0, %eax
2:
    movl %cr0, %eax
    orl $1, %eax
    movl %eax, %cr0
    ljmp $0x08, $3f
3:
    movw $0x10, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %fs
    movw %ax, %gs
    movw $0x10, %ax
    movw %ax, %ss
    movl l_esp_save, %esp
    popal
    sti
    ret
.size vga_set_mode, . - vga_set_mode
