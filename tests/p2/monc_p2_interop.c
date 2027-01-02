#include <stdio.h>
#include <string.h>

#include "monc_abi.h"

static int failures;

static void check_anchor(const char *expression, uint32_t expected_status) {
    MoncAbiResult result = {0};
    int32_t rc = monc_evaluate_anchor_v1(
        (const uint8_t *)expression, strlen(expression), &result
    );

    if (rc != MONC_ABI_OK || result.abi_version != MONC_ABI_VERSION ||
        result.status != expected_status || result.authorized != 0) {
        fprintf(stderr, "FAIL anchor %s: rc=%d status=%u authorized=%u\n",
                expression, rc, result.status, result.authorized);
        ++failures;
        return;
    }

    printf("PASS anchor %s -> status %u authorized 0\n",
           expression, result.status);
}

static void check_invalid(void) {
    MoncAbiResult result = {0};

    if (monc_evaluate_anchor_v1(NULL, 1, &result) != MONC_ABI_INVALID_ARGUMENT) {
        fprintf(stderr, "FAIL NULL input was not rejected\n");
        ++failures;
    }
    if (monc_evaluate_anchor_v1((const uint8_t *)">1", 2, NULL) !=
        MONC_ABI_INVALID_ARGUMENT) {
        fprintf(stderr, "FAIL NULL output was not rejected\n");
        ++failures;
    }
    if (monc_evaluate_anchor_v1((const uint8_t *)">9", 2, &result) !=
        MONC_ABI_UNSUPPORTED_INPUT) {
        fprintf(stderr, "FAIL unsupported anchor was not rejected\n");
        ++failures;
    }
}

int main(void) {
    if (monc_abi_version() != MONC_ABI_VERSION) {
        fprintf(stderr, "FAIL ABI version mismatch\n");
        return 1;
    }

    check_anchor("<0", MONC_ABI_STATUS_REJECTED);
    check_anchor("=5", MONC_ABI_STATUS_HELD);
    check_anchor(">1", MONC_ABI_STATUS_VALIDATED);
    check_invalid();

    if (failures != 0) {
        fprintf(stderr, "%d P2 ABI conformance failure(s)\n", failures);
        return 1;
    }

    puts("PASS: P2 C ABI anchor conformance (no authorization)");
    return 0;
}