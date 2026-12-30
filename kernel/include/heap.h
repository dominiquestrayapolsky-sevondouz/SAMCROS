#ifndef SAMCROS_HEAP_H
#define SAMCROS_HEAP_H

#include <stdint.h>

typedef struct heap {
    uint8_t *base;
    uint32_t size;
    uint32_t free_head;
    uint32_t free_bytes;
} heap_t;

/* Initializes a boundary-tag heap over [base, base + size). Returns 0 on success. */
int heap_init(heap_t *heap, void *base, uint32_t size);

/* Allocates size bytes (16-byte aligned payload). NULL when unavailable. */
void *heap_alloc(heap_t *heap, uint32_t size);

/* Returns a block to the heap, merging with free neighbours. NULL/foreign pointers are ignored. */
void heap_free(heap_t *heap, void *ptr);

uint32_t heap_free_bytes(const heap_t *heap);
uint32_t heap_total_bytes(const heap_t *heap);

#endif