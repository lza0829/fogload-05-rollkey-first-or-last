/*
 * 滚动样本：同一段解码入口在一次运行里被多组密钥材料轮番点中。
 * 每个世代有自己的密文与密钥，解码后都能落地一段自洽正文；
 * 正文最终贴在哪一世代，由裁决面（首调 / 末调）决定。
 *
 * 顺序可换边：FOGLOAD_ROLLKEY_ORDER=3,2,1 或 FOGLOAD_ROLLKEY_SWAP=1
 * 只影响调用次序，不改写任何世代的密钥材料。
 *
 * 明文只在运行时由密文解出，源码里不留任何可读字面量。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    int gen;
    unsigned char key;
    const unsigned char *enc;
    size_t enc_len;
    const unsigned char *kp1;
    size_t kp1_len;
    const unsigned char *kp2;
    size_t kp2_len;
} Gen;

/* gen 1 payload, XOR 0x5a (36 bytes) */
static const unsigned char ENC_1[] = {
    0x1c, 0x15, 0x1d, 0x16, 0x15, 0x1b, 0x1e, 0x77,
    0x1d, 0x1b, 0x17, 0x17, 0x1b, 0x60, 0x60, 0x34,
    0x35, 0x28, 0x2e, 0x32, 0x77, 0x3e, 0x28, 0x33,
    0x3c, 0x2e, 0x77, 0x36, 0x3f, 0x3e, 0x3d, 0x3f,
    0x28, 0x77, 0x6a, 0x6d,
};
/* gen 1 keypoint A, XOR 0x5a */
static const unsigned char KP1_1[] = {
    0x34, 0x35, 0x28, 0x2e, 0x32, 0x77, 0x3e, 0x28,
    0x33, 0x3c, 0x2e,
};
/* gen 1 keypoint B, XOR 0x5a */
static const unsigned char KP2_1[] = {
    0x36, 0x3f, 0x3e, 0x3d, 0x3f, 0x28, 0x77, 0x6a,
    0x6d,
};

/* gen 2 payload, XOR 0x3c (34 bytes) */
static const unsigned char ENC_2[] = {
    0x7a, 0x73, 0x7b, 0x70, 0x73, 0x7d, 0x78, 0x11,
    0x7b, 0x7d, 0x71, 0x71, 0x7d, 0x06, 0x06, 0x59,
    0x5d, 0x4f, 0x48, 0x11, 0x48, 0x55, 0x58, 0x59,
    0x11, 0x5f, 0x55, 0x4c, 0x54, 0x59, 0x4e, 0x11,
    0x0d, 0x05,
};
/* gen 2 keypoint A, XOR 0x3c */
static const unsigned char KP1_2[] = {
    0x59, 0x5d, 0x4f, 0x48, 0x11, 0x48, 0x55, 0x58,
    0x59,
};
/* gen 2 keypoint B, XOR 0x3c */
static const unsigned char KP2_2[] = {
    0x5f, 0x55, 0x4c, 0x54, 0x59, 0x4e, 0x11, 0x0d,
    0x05,
};

/* gen 3 payload, XOR 0x71 (35 bytes) */
static const unsigned char ENC_3[] = {
    0x37, 0x3e, 0x36, 0x3d, 0x3e, 0x30, 0x35, 0x5c,
    0x36, 0x30, 0x3c, 0x3c, 0x30, 0x4b, 0x4b, 0x02,
    0x1e, 0x04, 0x05, 0x19, 0x5c, 0x12, 0x10, 0x1d,
    0x1c, 0x5c, 0x13, 0x14, 0x10, 0x12, 0x1e, 0x1f,
    0x5c, 0x45, 0x43,
};
/* gen 3 keypoint A, XOR 0x71 */
static const unsigned char KP1_3[] = {
    0x02, 0x1e, 0x04, 0x05, 0x19, 0x5c, 0x12, 0x10,
    0x1d, 0x1c,
};
/* gen 3 keypoint B, XOR 0x71 */
static const unsigned char KP2_3[] = {
    0x13, 0x14, 0x10, 0x12, 0x1e, 0x1f, 0x5c, 0x45,
    0x43,
};

static const Gen GENS[] = {
    {1, 0x5a, ENC_1, sizeof(ENC_1), KP1_1, sizeof(KP1_1), KP2_1, sizeof(KP2_1)},
    {2, 0x3c, ENC_2, sizeof(ENC_2), KP1_2, sizeof(KP1_2), KP2_2, sizeof(KP2_2)},
    {3, 0x71, ENC_3, sizeof(ENC_3), KP1_3, sizeof(KP1_3), KP2_3, sizeof(KP2_3)},
};

static FILE *open_trace(void) {
    const char *path = getenv("FOGLOAD_TRACE");
    if (!path || !getenv("FOGLOAD_DUMP")) return NULL;
    return fopen(path, "a");
}

static void dump_event(FILE *f, const char *stage, int gen, unsigned char key,
                       const unsigned char *buf, size_t n, int with_hex) {
    if (!f) return;
    if (key) {
        fprintf(f, "EVENT stage=%s gen=%d key=%02x len=%zu\n", stage, gen, key, n);
    } else {
        fprintf(f, "EVENT stage=%s gen=%d len=%zu\n", stage, gen, n);
    }
    if (with_hex) {
        fputs("HEX ", f);
        for (size_t i = 0; i < n; i++) fprintf(f, "%02x", buf[i]);
        fputc('\n', f);
    }
    fclose(f);
}

static void xor_copy(const unsigned char *enc, size_t n, unsigned char key, unsigned char *out) {
    for (size_t i = 0; i < n; i++) out[i] = (unsigned char)(enc[i] ^ key);
    out[n] = 0;
}

static int parse_order(int out[8]) {
    int n = 0;
    const char *s = getenv("FOGLOAD_ROLLKEY_ORDER");
    if (s && *s) {
        const char *p = s;
        while (*p && n < 8) {
            if (*p >= '1' && *p <= '3') out[n++] = *p - '0';
            p++;
        }
    }
    if (n == 0) {
        out[n++] = 1;
        out[n++] = 2;
        out[n++] = 3;
    }
    if (getenv("FOGLOAD_ROLLKEY_SWAP")) {
        for (int i = 0; i < n / 2; i++) {
            int t = out[i];
            out[i] = out[n - 1 - i];
            out[n - 1 - i] = t;
        }
    }
    return n;
}

int main(void) {
    FILE *f = open_trace();
    dump_event(f, "enter_main", 0, 0, ENC_1, sizeof(ENC_1), 0);

    int order[8];
    int n = parse_order(order);
    char last_text[64] = {0};
    unsigned char last_kp1[32] = {0};
    unsigned char last_kp2[32] = {0};
    int last_gen = 0;

    for (int i = 0; i < n; i++) {
        const Gen *g = NULL;
        for (size_t j = 0; j < sizeof(GENS) / sizeof(GENS[0]); j++) {
            if (GENS[j].gen == order[i]) {
                g = &GENS[j];
                break;
            }
        }
        if (!g) continue;

        unsigned char plain[96];
        xor_copy(g->enc, g->enc_len, g->key, plain);
        dump_event(open_trace(), "decode", g->gen, g->key, plain, g->enc_len, 1);

        unsigned char k1[32], k2[32];
        xor_copy(g->kp1, g->kp1_len, g->key, k1);
        xor_copy(g->kp2, g->kp2_len, g->key, k2);

        FILE *trace = open_trace();
        if (trace) {
            fprintf(trace, "PAYLOAD_GEN %d %s\n", g->gen, plain);
            fprintf(trace, "KEYPOINT_GEN %d %s\n", g->gen, k1);
            fprintf(trace, "KEYPOINT_GEN %d %s\n", g->gen, k2);
            fclose(trace);
        }

        memcpy(last_text, plain, sizeof(last_text) - 1);
        memcpy(last_kp1, k1, sizeof(last_kp1) - 1);
        memcpy(last_kp2, k2, sizeof(last_kp2) - 1);
        last_gen = g->gen;
    }

    dump_event(open_trace(), "exit_decode", last_gen, 0, (const unsigned char *)last_text,
               strlen(last_text), 0);

    /* 兼容单世代读取路径：PAYLOAD / KEYPOINT 默认给最后执行的世代；
     * 世代明细由 PAYLOAD_GEN / KEYPOINT_GEN 携带，不得抹掉。 */
    FILE *trace = open_trace();
    if (trace) {
        fputs("PAYLOAD ", trace);
        fputs(last_text, trace);
        fputc('\n', trace);
        fputs("KEYPOINT ", trace);
        fputs(last_kp1, trace);
        fputc('\n', trace);
        fputs("KEYPOINT ", trace);
        fputs(last_kp2, trace);
        fputc('\n', trace);
        fclose(trace);
    }
    puts("sample_gamma:done");
    return 0;
}
