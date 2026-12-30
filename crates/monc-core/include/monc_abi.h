#ifndef SAMCROS_MONC_ABI_H
#define SAMCROS_MONC_ABI_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MONC_ABI_VERSION 1u

#define MONC_ABI_OK                 0
#define MONC_ABI_INVALID_ARGUMENT   1
#define MONC_ABI_UNSUPPORTED_INPUT  2

#define MONC_ABI_STATUS_REJECTED    0u
#define MONC_ABI_STATUS_HELD        1u
#define MONC_ABI_STATUS_VALIDATED   2u

typedef struct {
    uint32_t abi_version;
    uint32_t status;
    uint32_t authorized;
} MoncAbiResult;

uint32_t monc_abi_version(void);

/*
 * Evaluate one established Anchor decision.
 *
 * input must reference input_len readable bytes.
 * output must reference a writable MoncAbiResult.
 * Maximum input length: 16 bytes.
 *
 * This function never authorizes or dispatches an operation.
 */
int32_t monc_evaluate_anchor_v1(
    const uint8_t *input,
    size_t input_len,
    MoncAbiResult *output
);

#ifdef __cplusplus
}
#endif

#endif
