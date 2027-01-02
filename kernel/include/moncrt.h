#ifndef SAMCROS_MONCRT_H
#define SAMCROS_MONCRT_H

#include <stddef.h>

typedef void (*monc_out_fn)(const char *s);

void moncrt_init(void);
void moncrt_set_output(monc_out_fn out);
int moncrt_dispatch(const char *line);
void hermes_body(int x, int y, int w, int h);
void moncrt_ingest_serial(void);

#endif