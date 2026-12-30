#include "pmm.h"

static int bit_get(const pmm_t *pmm, uint64_t index) {
    return (int)((pmm->bits[index >> 3] >> (index & 7u)) & 1u);
}

static void bit_set(pmm_t *pmm, uint64_t index) {
    pmm->bits[index >> 3] |= (uint8_t)(1u << (index & 7u));
}

static void bit_clear(pmm_t *pmm, uint64_t index) {
    pmm->bits[index >> 3] &= (uint8_t)~(1u << (index & 7u));
}

int pmm_init(pmm_t *pmm, uint64_t frame_count) {
    if (!pmm || frame_count == 0u || frame_count > PMM_MAX_FRAMES) return -1;

    uint64_t bytes = (frame_count + 7u) / 8u;
    for (uint64_t i = 0; i < bytes; ++i) pmm->bits[i] = 0u;

    pmm->frame_count = frame_count;
    pmm->free_frames = frame_count;
    return 0;
}

int pmm_alloc_frame(pmm_t *pmm, uint64_t *frame_index) {
    if (!pmm || !frame_index) return -1;

    for (uint64_t i = 0; i < pmm->frame_count; ++i) {
        if (!bit_get(pmm, i)) {
            bit_set(pmm, i);
            --pmm->free_frames;
            *frame_index = i;
            return 0;
        }
    }
    return -1;
}

int pmm_free_frame(pmm_t *pmm, uint64_t frame_index) {
    if (!pmm || frame_index >= pmm->frame_count) return -1;
    if (!bit_get(pmm, frame_index)) return -1;

    bit_clear(pmm, frame_index);
    ++pmm->free_frames;
    return 0;
}

int pmm_reserve_range(pmm_t *pmm, uint64_t addr, uint64_t len) {
    if (!pmm || len == 0u) return 0;
    if (addr > UINT64_MAX - len) len = UINT64_MAX - addr;

    uint64_t first = addr >> PMM_FRAME_SHIFT;
    uint64_t last = (addr + len - 1u) >> PMM_FRAME_SHIFT;
    if (first >= pmm->frame_count) return 0;
    if (last >= pmm->frame_count) last = pmm->frame_count - 1u;

    for (uint64_t i = first; i <= last; ++i) {
        if (!bit_get(pmm, i)) {
            bit_set(pmm, i);
            --pmm->free_frames;
        }
    }
    return 0;
}

int pmm_alloc_contiguous(pmm_t *pmm, uint64_t count, uint64_t *first_index) {
    if (!pmm || !first_index || count == 0u || count > pmm->frame_count) return -1;

    uint64_t run_start = 0;
    uint64_t run = 0;

    for (uint64_t i = 0; i < pmm->frame_count; ++i) {
        if (bit_get(pmm, i)) {
            run = 0;
            continue;
        }
        if (run == 0u) run_start = i;
        if (++run == count) {
            for (uint64_t j = run_start; j < run_start + count; ++j) bit_set(pmm, j);
            pmm->free_frames -= count;
            *first_index = run_start;
            return 0;
        }
    }
    return -1;
}

uint64_t pmm_free_frames(const pmm_t *pmm) {
    return pmm ? pmm->free_frames : 0u;
}

uint64_t pmm_total_frames(const pmm_t *pmm) {
    return pmm ? pmm->frame_count : 0u;
}