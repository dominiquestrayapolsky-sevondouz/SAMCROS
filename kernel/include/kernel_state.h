#ifndef SAMCROS_KERNEL_STATE_H
#define SAMCROS_KERNEL_STATE_H

#include "pmm.h"
#include "heap.h"

extern pmm_t g_pmm;
extern heap_t g_heap;
extern int g_heap_ready;

#endif