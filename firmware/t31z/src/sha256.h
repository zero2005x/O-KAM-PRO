#ifndef OKAM_SHA256_H
#define OKAM_SHA256_H

#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint32_t state[8];
    uint64_t bitlen;
    uint8_t data[64];
    size_t datalen;
} okam_sha256_ctx;

void okam_sha256_init(okam_sha256_ctx *ctx);
void okam_sha256_update(okam_sha256_ctx *ctx, const uint8_t *data, size_t len);
void okam_sha256_final(okam_sha256_ctx *ctx, uint8_t hash[32]);
int okam_sha256_file_hex(const char *path, char out_hex[65]);

#endif
