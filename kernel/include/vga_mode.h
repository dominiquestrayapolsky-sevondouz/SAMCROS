#include <stdint.h>

/* Set a VGA graphics mode from protected mode using a short real-mode
 * trampoline, then return to the kernel with its original stack and
 * segments restored. Returns 0 on success, 1 if the BIOS refused the mode. */
int vga_set_mode(uint16_t mode);