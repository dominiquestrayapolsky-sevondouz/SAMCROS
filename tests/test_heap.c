#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "heap.h"

static int failures;

#define CHECK(condition)                                                     \
    do {                                                                     \
        if (!(condition)) {                                                  \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);      \
            ++failures;                                                      \
        }                                                                    \
    } while (0)

static uint8_t arena[8192] __attribute__((aligned(16)));

static void test_lifecycle_and_split(void) {
    heap_t h;
    CHECK(heap_init(&h, arena, sizeof(arena)) == 0);
    CHECK(heap_total_bytes(&h) == 8192);
    CHECK(heap_free_bytes(&h) == 8192);

    void *a = heap_alloc(&h, 100);
    CHECK(a != NULL);
    CHECK(((uintptr_t)a % 16u) == 0);
    CHECK(heap_free_bytes(&h) == 8192u - (16u + 112u));

    void *b = heap_alloc(&h, 200);
    void *c = heap_alloc(&h, 300);
    CHECK(b != NULL && c != NULL);
    CHECK(((uintptr_t)b % 16u) == 0);
    CHECK(((uintptr_t)c % 16u) == 0);

    heap_free(&h, a);
    heap_free(&h, b);
    heap_free(&h, c);
    CHECK(heap_free_bytes(&h) == 8192);

    void *big = heap_alloc(&h, 7000);
    CHECK(big != NULL);
    CHECK(((uintptr_t)big % 16u) == 0);

    heap_free(&h, big);
    CHECK(heap_free_bytes(&h) == 8192);
}

static void test_double_free_and_bad_inputs(void) {
    heap_t h;
    CHECK(heap_init(&h, arena, sizeof(arena)) == 0);

    void *p = heap_alloc(&h, 64);
    CHECK(p != NULL);
    heap_free(&h, p);
    uint32_t after_free = heap_free_bytes(&h);
    CHECK(after_free == 8192u);

    heap_free(&h, p);
    heap_free(&h, NULL);
    heap_free(&h, (void *)1);
    CHECK(heap_free_bytes(&h) == after_free);

    CHECK(heap_alloc(&h, 0) == NULL);
    CHECK(heap_alloc(&h, 100000u) == NULL);

    heap_t tiny;
    uint8_t small[64];
    CHECK(heap_init(&tiny, small, 32) == -1);
}

static void test_exhaust_and_reclaim(void) {
    heap_t h;
    CHECK(heap_init(&h, arena, sizeof(arena)) == 0);

    void *ptrs[128];
    int n = 0;
    while (n < 128) {
        void *p = heap_alloc(&h, 64);
        if (!p) break;
        ptrs[n++] = p;
    }
    CHECK(n > 0);
    CHECK(heap_alloc(&h, 64) == NULL);

    for (int i = 0; i < n; ++i) heap_free(&h, ptrs[i]);
    CHECK(heap_free_bytes(&h) == 8192);

    void *all = heap_alloc(&h, 8000);
    CHECK(all != NULL);
    CHECK(((uintptr_t)all % 16u) == 0);
}

static void test_alignment_and_rounds(void) {
    heap_t h;
    uint8_t small[1000];
    CHECK(heap_init(&h, small, 1000) == 0);
    CHECK(heap_total_bytes(&h) == 992);

    uint32_t sizes[] = {1, 15, 16, 17, 31, 32, 33, 100, 400};
    for (size_t i = 0; i < sizeof(sizes) / sizeof(sizes[0]); ++i) {
        void *p = heap_alloc(&h, sizes[i]);
        CHECK(p != NULL);
        if (p != NULL) {
            CHECK(((uintptr_t)p % 16u) == 0);
            heap_free(&h, p);
        }
        CHECK(heap_free_bytes(&h) == 992);
    }
}

int main(void) {
    test_lifecycle_and_split();
    test_double_free_and_bad_inputs();
    test_exhaust_and_reclaim();
    test_alignment_and_rounds();

    if (failures) {
        printf("%d check(s) failed\n", failures);
        return 1;
    }
    printf("heap tests: all checks passed\n");
    return 0;
}