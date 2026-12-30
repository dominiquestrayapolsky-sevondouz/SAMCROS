#include <stdio.h>
#include <string.h>

#include "monc_abi.h"

static int check_anchor(
    const char *expression,
    uint32_t expected_status
) {
    MoncAbiResult result = {0};

    int32_t rc = monc_evaluate_anchor_v1(
        (const uint8_t *)expression,
        strlen(expression),
        &result
    );

    if (rc != MONC_ABI_OK) {
        fprintf(stderr, "ABI call failed for %s: %d\n", expression, rc);
        return 1;
    }

    if (result.abi_version != MONC_ABI_VERSION ||
        result.status != expected_status ||
        result.authorized != 0) {
        fprintf(stderr, "Unexpected ABI result for %s\n", expression);
        return 1;
    }

    printf("PASS: %s -> status %u, authorized %u\n",
           expression, result.status, result.authorized);

    return 0;
}

int main(void) {
    if (monc_abi_version() != MONC_ABI_VERSION) {
        fprintf(stderr, "ABI version mismatch\n");
        return 1;
    }

    if (check_anchor("<0", MONC_ABI_STATUS_REJECTED)) return 1;
    if (check_anchor("=5", MONC_ABI_STATUS_HELD)) return 1;
    if (check_anchor(">1", MONC_ABI_STATUS_VALIDATED)) return 1;

    MoncAbiResult result = {0};

    if (monc_evaluate_anchor_v1(
            (const uint8_t *)">9", 2, &result
        ) != MONC_ABI_UNSUPPORTED_INPUT) {
        fprintf(stderr, "Unsupported input was not rejected\n");
        return 1;
    }

    if (monc_evaluate_anchor_v1(NULL, 1, &result)
        != MONC_ABI_INVALID_ARGUMENT) {
        fprintf(stderr, "Invalid pointer was not rejected\n");
        return 1;
    }

    if (monc_evaluate_anchor_v1(
            (const uint8_t *)">1", 2, NULL
        ) != MONC_ABI_INVALID_ARGUMENT) {
        fprintf(stderr, "Invalid output pointer was not rejected\n");
        return 1;
    }

    puts("PASS: invalid and unsupported inputs rejected");
    puts("PASS: ABI never authorizes operations");

    return 0;
}
