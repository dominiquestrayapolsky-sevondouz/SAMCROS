#ifndef SAMCROS_PMM_H
#define SAMCROS_PMM_H

#include <stdint.h>

#define PMM_FRAME_SIZE 4096u
#define PMM_FRAME_SHIFT 12u
#define PMM_MAX_FRAMES 65536u
#define PMM_BITMAP_BYTES ((PMM_MAX_FRAMES + 7u) / 8u)

typedef struct {
    uint8_t bits[PMM_BITMAP_BYTES];
    uint64_t frame_count;
    uint64_t free_frames;
} pmm_t;

/*
 * Initializes a frame allocator over frame_count frames (<= PMM_MAX_FRAMES).
 * All frames start free; the caller reserves ranges by allocating them.
 * Returns 0 on success, -1 on bad arguments.
 */
int pmm_init(pmm_t *pmm, uint64_t frame_count);

/* Allocates the first free frame. Returns 0 and writes its index, or -1. */
int pmm_alloc_frame(pmm_t *pmm, uint64_t *frame_index);

/* Returns a frame to the pool. Fails if the index is out of range or already free. */
int pmm_free_frame(pmm_t *pmm, uint64_t frame_index);

/* Allocates count contiguous free frames. Returns 0 and the first index, or -1. */
int pmm_alloc_contiguous(pmm_t *pmm, uint64_t count, uint64_t *first_index);

/* Marks every frame overlapping [addr, addr+len) reserved. Returns 0. */
int pmm_reserve_range(pmm_t *pmm, uint64_t addr, uint64_t len);

uint64_t pmm_free_frames(const pmm_t *pmm);
uint64_t pmm_total_frames(const pmm_t *pmm);

#endif