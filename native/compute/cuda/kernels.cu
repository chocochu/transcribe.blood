// CUDA kernels. bridge.c chooses the grid and passes buffers, then uint arguments.
typedef unsigned int uint;
typedef unsigned long long u64;

// GGUF Q8_0: 32 signed bytes scaled by one half. Blocks are 2-byte aligned.
struct Q8 { unsigned short d; signed char q[32]; };
static_assert(sizeof(Q8) == 34, "Q8_0 block size");
struct Half { unsigned short v; };

__device__ __forceinline__ float half_to_float(unsigned short h) {
    float f;
    asm("cvt.f32.f16 %0, %1;" : "=f"(f) : "h"(h));
    return f;
}

// Read `count` weights of one column, starting at `at` within a block of 32.
// A Q8_0 weight times its scale fits in a float exactly.
template <uint Count>
__device__ __forceinline__ void load(const Q8 *w, uint k, uint col, uint block, uint at, float *out) {
    const Q8 &b = w[u64(col) * (k / 32) + block];
    const float d = half_to_float(b.d);
    for (uint i = 0; i < Count; i += 2) {
        const short pair = *(const short *)(b.q + at + i);
        out[i] = float((signed char)(pair & 0xff)) * d;
        out[i + 1] = float(pair >> 8) * d;
    }
}
template <uint Count>
__device__ __forceinline__ void load(const Half *w, uint k, uint col, uint block, uint at, float *out) {
    const uint first = block * 32 + at;
    for (uint i = 0; i < Count; ++i)
        out[i] = first + i < k ? half_to_float(w[u64(col) * k + first + i].v) : 0.0f;
}
template <uint Count>
__device__ __forceinline__ void load(const float *w, uint k, uint col, uint block, uint at, float *out) {
    const uint first = block * 32 + at;
    for (uint i = 0; i < Count; ++i)
        out[i] = first + i < k ? w[u64(col) * k + first + i] : 0.0f;
}

// Y[m,n] = X[m,k] * W[n,k]^T. Each output adds K in order within segments of
// eight blocks, then adds the segments in order. Both kernels below follow
// this, so a row does not depend on how many others share its batch.
constexpr uint SEGMENT = 8;

// Up to eight rows: one thread per column and segment, reading weights once.
template <typename W, uint Rows>
__device__ __forceinline__ void mm_short(const W *w, const float *x, float *y, uint k, uint n, uint m, uint segments) {
    __shared__ float sums[1024];
    const uint cols = blockDim.x / segments;
    const uint c = threadIdx.x % cols, segment = threadIdx.x / cols;
    const uint col = blockIdx.x * cols + c, row = blockIdx.y * Rows;
    const uint blocks = (k + 31) / 32;
    float acc[Rows];
    for (uint r = 0; r < Rows; ++r) acc[r] = 0.0f;
    if (col < n) {
        const uint end = min((segment + 1) * SEGMENT, blocks);
        for (uint block = segment * SEGMENT; block < end; ++block) {
            for (uint at = 0; at < 32; at += 8) {
                float v[8];
                load<8>(w, k, col, block, at, v);
                const uint first = block * 32 + at;
                for (uint r = 0; r < Rows; ++r) {
                    if (row + r >= m) break;
                    const float *src = x + u64(row + r) * k + first;
                    for (uint i = 0; i < 8; ++i)
                        if (first + i < k) acc[r] = fmaf(src[i], v[i], acc[r]);
                }
            }
        }
    }
    // Rows share the staging area in turn, which bounds it for large K.
    for (uint r = 0; r < Rows; ++r) {
        sums[threadIdx.x] = acc[r];
        __syncthreads();
        if (segment == 0 && col < n && row + r < m) {
            float total = sums[c];
            for (uint s = 1; s < segments; ++s) total += sums[s * cols + c];
            y[u64(row + r) * n + col] = total;
        }
        __syncthreads();
    }
}

// Larger batches: 32 rows by 64 columns, with 4 x 4 outputs per thread.
template <typename W>
__device__ __forceinline__ void mm_tile(const W *w, const float *x, float *y, uint k, uint n, uint m) {
    __shared__ float4 xs[32][8], ws[64][8];
    const uint t = threadIdx.x, row = blockIdx.y * 32, col = blockIdx.x * 64;
    const uint r0 = t / 16 * 4, c0 = t % 16 * 4;
    const bool active = row + r0 < m && col + c0 < n;
    const uint blocks = (k + 31) / 32;
    float acc[4][4], total[4][4];
    for (uint r = 0; r < 4; ++r)
        for (uint c = 0; c < 4; ++c) acc[r][c] = total[r][c] = 0.0f;

    for (uint block = 0; block < blocks; ++block) {
        // Eight inputs and sixteen weights per thread.
        const uint xr = t / 4, xk = t % 4 * 8;
        for (uint j = 0; j < 8; j += 4) {
            const uint at = block * 32 + xk + j;
            const float *src = x + u64(min(row + xr, m - 1)) * k + at;
            xs[xr][(xk + j) / 4] = make_float4(at < k ? src[0] : 0.0f, at + 1 < k ? src[1] : 0.0f,
                                               at + 2 < k ? src[2] : 0.0f, at + 3 < k ? src[3] : 0.0f);
        }
        const uint wc = t / 2, wk = t % 2 * 16;
        float v[16];
        load<16>(w, k, min(col + wc, n - 1), block, wk, v);
        for (uint j = 0; j < 4; ++j)
            ws[wc][wk / 4 + j] = make_float4(v[4 * j], v[4 * j + 1], v[4 * j + 2], v[4 * j + 3]);
        __syncthreads();
        if (active) {
            for (uint j = 0; j < 8; ++j) {
                float4 a[4], b[4];
                for (uint i = 0; i < 4; ++i) { a[i] = xs[r0 + i][j]; b[i] = ws[c0 + i][j]; }
                for (uint r = 0; r < 4; ++r) {
                    for (uint c = 0; c < 4; ++c) {
                        float s = acc[r][c];
                        s = fmaf(a[r].x, b[c].x, s);
                        s = fmaf(a[r].y, b[c].y, s);
                        s = fmaf(a[r].z, b[c].z, s);
                        acc[r][c] = fmaf(a[r].w, b[c].w, s);
                    }
                }
            }
            if (block % SEGMENT == SEGMENT - 1 || block + 1 == blocks) {
                for (uint r = 0; r < 4; ++r) {
                    for (uint c = 0; c < 4; ++c) {
                        total[r][c] = block < SEGMENT ? acc[r][c] : total[r][c] + acc[r][c];
                        acc[r][c] = 0.0f;
                    }
                }
            }
        }
        __syncthreads();
    }
    for (uint r = 0; r < 4; ++r)
        for (uint c = 0; c < 4; ++c)
            if (row + r0 + r < m && col + c0 + c < n) y[u64(row + r0 + r) * n + col + c0 + c] = total[r][c];
}

#define PRODUCTS(TYPE, W) \
    extern "C" __global__ void mm_one_##TYPE(const W *w, const float *x, float *y, uint k, uint n, uint m, uint s) { \
        mm_short<W, 1>(w, x, y, k, n, m, s); \
    } \
    extern "C" __global__ void mm_short_##TYPE(const W *w, const float *x, float *y, uint k, uint n, uint m, uint s) { \
        mm_short<W, 8>(w, x, y, k, n, m, s); \
    } \
    extern "C" __global__ void mm_tile_##TYPE(const W *w, const float *x, float *y, uint k, uint n, uint m, uint) { \
        mm_tile<W>(w, x, y, k, n, m); \
    }
PRODUCTS(q8, Q8)
PRODUCTS(f16, Half)
PRODUCTS(f32, float)
