#include <stdint.h>
#include <stddef.h>
#include "heap.h"

#define HEAP_ALIGN 16u
#define HEAP_MASK 0xFFFFFFF0u
#define HEAP_HEADER 16u
#define HEAP_FOOTER 8u
#define HEAP_MIN_BLOCK (HEAP_HEADER + HEAP_FOOTER + 16u)
#define HEAP_NONE 0xFFFFFFFFu

typedef struct block_hdr {
    uint32_t size;   /* total bytes including header, multiple of 16 */
    uint32_t free;
    uint32_t next;   /* offset from heap base, 0 = none */
    uint32_t prev;
} block_hdr;

typedef struct block_ftr {
    uint32_t size;
    uint32_t free;
} block_ftr;

static block_hdr *blk(heap_t *h, uint32_t off) {
    return (block_hdr *)(h->base + off);
}

static block_ftr *ftr_at(heap_t *h, uint32_t off, uint32_t size) {
    return (block_ftr *)(h->base + off + size - HEAP_FOOTER);
}

static void free_list_insert(heap_t *h, uint32_t off) {
    block_hdr *b = blk(h, off);
    b->next = h->free_head;
    b->prev = HEAP_NONE;
    if (h->free_head != HEAP_NONE) blk(h, h->free_head)->prev = off;
    h->free_head = off;
    h->free_bytes += b->size;
}

static void free_list_unlink(heap_t *h, uint32_t off) {
    block_hdr *b = blk(h, off);
    if (b->next != HEAP_NONE) blk(h, b->next)->prev = b->prev;
    if (b->prev != HEAP_NONE) blk(h, b->prev)->next = b->next;
    else h->free_head = b->next;
    h->free_bytes -= b->size;
    b->next = 0;
    b->prev = 0;
}

int heap_init(heap_t *h, void *base, uint32_t size) {
    if (!h || !base || size < HEAP_MIN_BLOCK) return -1;

    h->base = (uint8_t *)base;
    h->size = size & HEAP_MASK;
    if (h->size < HEAP_MIN_BLOCK) return -1;
    h->free_head = HEAP_NONE;
    h->free_bytes = 0;

    uint32_t off = 0;
    block_hdr *b = blk(h, off);
    b->size = h->size;
    b->free = 1;
    b->next = 0;
    b->prev = 0;

    block_ftr *f = ftr_at(h, off, h->size);
    f->size = h->size;
    f->free = 1;

    free_list_insert(h, off);
    return 0;
}

void *heap_alloc(heap_t *h, uint32_t size) {
    if (!h || size == 0u) return NULL;

    uint32_t need = (size + HEAP_ALIGN - 1u) & HEAP_MASK;
    uint32_t total = need + HEAP_HEADER;
    if (total > h->size) return NULL;

    for (uint32_t off = h->free_head; off != HEAP_NONE; off = blk(h, off)->next) {
        block_hdr *b = blk(h, off);
        if (b->size < total) continue;

        free_list_unlink(h, off);
        uint32_t rest = b->size - total;

        if (rest >= HEAP_MIN_BLOCK) {
            uint32_t rest_off = off + total;
            block_hdr *r = blk(h, rest_off);
            r->size = rest;
            r->free = 1;
            r->next = 0;
            r->prev = 0;

            block_ftr *rf = ftr_at(h, rest_off, rest);
            rf->size = rest;
            rf->free = 1;

            b->size = total;
            block_ftr *bf = ftr_at(h, off, total);
            bf->size = total;
            bf->free = 0;

            free_list_insert(h, rest_off);
        } else {
            block_ftr *bf = ftr_at(h, off, b->size);
            bf->size = b->size;
            bf->free = 0;
        }

        b->free = 0;
        return (uint8_t *)h->base + off + HEAP_HEADER;
    }
    return NULL;
}

void heap_free(heap_t *h, void *ptr) {
    if (!h || !ptr) return;

    uintptr_t addr = (uintptr_t)ptr;
    uintptr_t base_addr = (uintptr_t)h->base;
    if (addr < base_addr || addr >= base_addr + h->size) return;

    uint32_t off = (uint32_t)(addr - base_addr);
    if (off < HEAP_HEADER) return;
    off -= HEAP_HEADER;
    if (off + HEAP_HEADER > h->size) return;

    block_hdr *b = blk(h, off);
    if (b->free) return;

    block_ftr *bf = ftr_at(h, off, b->size);
    bf->size = b->size;
    bf->free = 1;

    uint32_t next_off = off + b->size;
    if (next_off + HEAP_FOOTER <= h->size) {
        block_hdr *nb = blk(h, next_off);
        block_ftr *nf = ftr_at(h, next_off, nb->size);
        if (nf->free) {
            free_list_unlink(h, next_off);
            b->size += nb->size;
            block_ftr *merged_ftr = ftr_at(h, off, b->size);
            merged_ftr->size = b->size;
            merged_ftr->free = 1;
        }
    }

    if (off >= HEAP_FOOTER) {
        block_ftr *pf = (block_ftr *)(h->base + off - HEAP_FOOTER);
        if (pf->free) {
            uint32_t prev_off = off - pf->size;
            block_hdr *pb = blk(h, prev_off);
            free_list_unlink(h, prev_off);
            pb->size += b->size;
            off = prev_off;
            b = pb;
            block_ftr *pf2 = ftr_at(h, prev_off, pb->size);
            pf2->size = pb->size;
            pf2->free = 1;
        }
    }

    b->free = 1;
    free_list_insert(h, off);
}

uint32_t heap_free_bytes(const heap_t *h) {
    return h ? h->free_bytes : 0u;
}

uint32_t heap_total_bytes(const heap_t *h) {
    return h ? h->size : 0u;
}