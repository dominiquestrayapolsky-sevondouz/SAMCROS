#include <stdint.h>
#include <stdio.h>

#include "pmm.h"

static int failures;

#define CHECK(condition)                                                     \
    do {                                                                     \
        if (!(condition)) {                                                  \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);      \
            ++failures;                                                      \
        }                                                                    \
    } while (0)

static void test_basic_lifecycle(void) {
    pmm_t pmm;
    uint64_t index = 0;

    CHECK(pmm_init(&pmm, 100) == 0);
    CHECK(pmm_total_frames(&pmm) == 100);
    CHECK(pmm_free_frames(&pmm) == 100);

    CHECK(pmm_alloc_frame(&pmm, &index) == 0);
    CHECK(index == 0);
    CHECK(pmm_free_frames(&pmm) == 99);

    CHECK(pmm_alloc_frame(&pmm, &index) == 0);
    CHECK(index == 1);
    CHECK(pmm_alloc_frame(&pmm, &index) == 0);
    CHECK(index == 2);
    CHECK(pmm_alloc_frame(&pmm, &index) == 0);
    CHECK(index == 3);
    CHECK(pmm_free_frames(&pmm) == 96);

    CHECK(pmm_free_frame(&pmm, 2) == 0);
    CHECK(pmm_free_frames(&pmm) == 97);
    CHECK(pmm_alloc_frame(&pmm, &index) == 0);
    CHECK(index == 2);
    CHECK(pmm_free_frames(&pmm) == 96);

    CHECK(pmm_free_frame(&pmm, 2) == 0);
    CHECK(pmm_free_frame(&pmm, 2) == -1);
    CHECK(pmm_free_frame(&pmm, 9999) == -1);
    CHECK(pmm_free_frame(&pmm, 100) == -1);
}

static void test_contiguous(void) {
    pmm_t pmm;
    uint64_t first = 0;

    CHECK(pmm_init(&pmm, 64) == 0);
    CHECK(pmm_alloc_contiguous(&pmm, 5, &first) == 0);
    CHECK(first == 0);
    CHECK(pmm_free_frames(&pmm) == 59);
    CHECK(pmm_alloc_contiguous(&pmm, 5, &first) == 0);
    CHECK(first == 5);
    CHECK(pmm_free_frames(&pmm) == 54);

    for (uint64_t i = 0; i < 5; ++i) CHECK(pmm_free_frame(&pmm, i) == 0);
    for (uint64_t i = 5; i < 10; ++i) CHECK(pmm_free_frame(&pmm, i) == 0);
    CHECK(pmm_free_frames(&pmm) == 64);
    CHECK(pmm_alloc_contiguous(&pmm, 5, &first) == 0);
    CHECK(first == 0);

    CHECK(pmm_alloc_contiguous(&pmm, 65, &first) == -1);
    CHECK(pmm_alloc_contiguous(&pmm, 0, &first) == -1);
}

static void test_partial_bitmap_byte(void) {
    pmm_t pmm;
    uint64_t index = 0;

    CHECK(pmm_init(&pmm, 20) == 0);
    for (uint64_t i = 0; i < 20; ++i) CHECK(pmm_alloc_frame(&pmm, &index) == 0);
    CHECK(index == 19);
    CHECK(pmm_free_frames(&pmm) == 0);
    CHECK(pmm_alloc_frame(&pmm, &index) == -1);

    for (uint64_t i = 0; i < 20; ++i) CHECK(pmm_free_frame(&pmm, i) == 0);
    CHECK(pmm_free_frames(&pmm) == 20);
    CHECK(pmm_alloc_frame(&pmm, &index) == 0);
    CHECK(index == 0);
}

static void test_invalid_init(void) {
    pmm_t pmm;

    CHECK(pmm_init(&pmm, 0) == -1);
    CHECK(pmm_init(&pmm, PMM_MAX_FRAMES + 1u) == -1);
    CHECK(pmm_init(NULL, 10) == -1);
    CHECK(pmm_alloc_frame(NULL, &(uint64_t){0}) == -1);
    CHECK(pmm_alloc_frame(&(pmm_t){0}, NULL) == -1);
}

int main(void) {
    test_basic_lifecycle();
    test_contiguous();
    test_partial_bitmap_byte();
    test_invalid_init();

    if (failures) {
        printf("%d check(s) failed\n", failures);
        return 1;
    }
    printf("PMM tests: all checks passed\n");
    return 0;
}