// CUDA kernels. bridge.c chooses the grid and passes buffers, then 4-byte arguments.
#include <float.h>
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
__device__ __forceinline__ unsigned short float_to_half(float f) {
    unsigned short h;
    asm("cvt.rn.f16.f32 %0, %1;" : "=h"(h) : "f"(f));
    return h;
}

// Weights `block * 32` to `block * 32 + 31` of one column, or zeros past the
// end. Fetch the block early, prepare it once it is needed, then decode four at
// a time. Q8_0 and half weights
// are only 2-byte aligned. `mid` means they start in the middle of a word.
__device__ __forceinline__ const uint *word_at(const void *p) { return (const uint *)((u64)p & ~3ull); }
__device__ __forceinline__ bool mid_word(const void *p) { return (u64)p & 2; }

template <typename W> struct Weights;

template <> struct Weights<Q8> {
    uint4 raw[3];
    uint words[9], offset;
    float scale;
    __device__ __forceinline__ void fetch(const Q8 *w, uint k, uint col, uint block) {
        const u64 at = (u64)(w + u64(col) * (k / 32) + block);
        const uint4 *p = (const uint4 *)(at & ~15ull);
        raw[0] = p[0];
        raw[1] = p[1];
        raw[2] = p[2];
        offset = at & 15;
    }
    __device__ __forceinline__ void prepare() {
        const uint4 a = raw[0], b = raw[1], c = raw[2];
        const uint all[12] = {a.x, a.y, a.z, a.w, b.x, b.y, b.z, b.w, c.x, c.y, c.z, c.w};
        uint half[10];
#pragma unroll
        for (uint i = 0; i < 10; ++i) half[i] = offset & 8 ? all[i + 2] : all[i];
#pragma unroll
        for (uint i = 0; i < 9; ++i) words[i] = offset & 4 ? half[i + 1] : half[i];
        scale = half_to_float((unsigned short)(offset & 2 ? words[0] >> 16 : words[0]));
    }
    // A weight times its scale fits in a float exactly.
    __device__ __forceinline__ float4 four(uint i) const {
        const uint q = offset & 2 ? words[i + 1] : words[i] >> 16 | words[i + 1] << 16;
        return make_float4(float((signed char)q) * scale, float((signed char)(q >> 8)) * scale,
                           float((signed char)(q >> 16)) * scale, float((signed char)(q >> 24)) * scale);
    }
};

template <> struct Weights<Half> {
    uint words[17];
    bool mid;
    __device__ __forceinline__ void fetch(const Half *w, uint k, uint col, uint block) {
        const uint first = block * 32, left = first < k ? k - first : 0;
        const Half *b = w + u64(col) * k + first;
        const uint *p = word_at(b);
        mid = mid_word(b);
#pragma unroll
        for (uint i = 0; i < 17; ++i) {
            // Halves before this word, counting the one ahead of the block.
            const uint before = 2 * i, end = left + mid;
            words[i] = before + 1 < end ? p[i] : before < end ? p[i] & 0xffff : 0;
        }
    }
    __device__ __forceinline__ void prepare() {}
    __device__ __forceinline__ float4 four(uint i) const {
        const uint a = mid ? words[2 * i] >> 16 | words[2 * i + 1] << 16 : words[2 * i];
        const uint b = mid ? words[2 * i + 1] >> 16 | words[2 * i + 2] << 16 : words[2 * i + 1];
        return make_float4(half_to_float((unsigned short)a), half_to_float((unsigned short)(a >> 16)),
                           half_to_float((unsigned short)b), half_to_float((unsigned short)(b >> 16)));
    }
};

// Up to four floats from a row of k, or zeros past the end.
__device__ __forceinline__ float4 four_of(const float *row, uint first, uint k) {
    if (first + 4 <= k && !((u64)(row + first) & 15)) return *(const float4 *)(row + first);
    return make_float4(first < k ? row[first] : 0.0f, first + 1 < k ? row[first + 1] : 0.0f,
                       first + 2 < k ? row[first + 2] : 0.0f, first + 3 < k ? row[first + 3] : 0.0f);
}

template <> struct Weights<float> {
    const float *column;
    uint first, size;
    __device__ __forceinline__ void fetch(const float *w, uint k, uint col, uint block) {
        column = w + u64(col) * k;
        first = block * 32;
        size = k;
    }
    __device__ __forceinline__ void prepare() {}
    __device__ __forceinline__ float4 four(uint i) const { return four_of(column, first + 4 * i, size); }
};

// Every lane gets the same total, added in the same order for every warp.
__device__ __forceinline__ float warp_sum(float v) {
#pragma unroll
    for (uint d = 16; d; d >>= 1) v += __shfl_xor_sync(~0u, v, d);
    return v;
}

// Add all lanes of 32 values at once, halving the values each lane holds at
// every step. Lane t ends up with warp_sum of value t in p[0].
// Recursion instead of loops keeps the array in registers on older cards.
template <uint Half, uint T = 0>
__device__ __forceinline__ void fold(float *p, uint lane) {
    const bool upper = lane & Half;
    const float low = p[T], high = p[T + Half];
    p[T] = (upper ? high : low) + __shfl_xor_sync(~0u, upper ? low : high, Half);
    if constexpr (T + 1 < Half) fold<Half, T + 1>(p, lane);
    else if constexpr (Half > 1) fold<Half / 2>(p, lane);
}

// Products read inputs in an order that gives neighboring lanes neighboring
// values: [row][1024 of K][8 fours][32 blocks], as float4.
__device__ __forceinline__ uint packed_at(uint four) { return four / 256 * 256 + four % 8 * 32 + four / 8 % 32; }

extern "C" __global__ void mm_pack(const float *x, float4 *packed, uint k) {
    const uint blocks = (k + 31) / 32, four = blockIdx.x * blockDim.x + threadIdx.x;
    if (four >= blocks * 8) return;
    const u64 stride = u64((blocks + 31) / 32) * 256;
    packed[blockIdx.y * stride + packed_at(four)] = four_of(x + u64(blockIdx.y) * k, four * 4, k);
}

// Y[m,n] = X[m,k] * W[n,k]^T. A warp owns Cols columns and up to Rows rows,
// with one lane per 32 values in K, so weights are read in order and once for
// all rows. Every kernel adds the lanes of 1024 values as in warp_sum, then
// those sums in order. A row thus has the same bits alone and in any batch,
// which verifying drafts needs.
//
// Add one block of 32 values. `x` holds its inputs as eight fours, `step` apart,
// and `stride` separates rows.
template <uint Rows, uint Cols, typename W>
__device__ __forceinline__ void add_block(Weights<W> *weights, const float4 *x, uint step, u64 stride, uint count,
                                          float *acc) {
#pragma unroll
    for (uint c = 0; c < Cols; ++c) weights[c].prepare();
#pragma unroll
    for (uint i = 0; i < 8; ++i) {
        float4 b[Cols];
#pragma unroll
        for (uint c = 0; c < Cols; ++c) b[c] = weights[c].four(i);
#pragma unroll
        for (uint r = 0; r < Rows; ++r) {
            if (r >= count) continue;
            const float4 a = x[r * stride + i * step];
#pragma unroll
            for (uint c = 0; c < Cols; ++c) {
                float s = acc[r * Cols + c];
                s = fmaf(a.x, b[c].x, s);
                s = fmaf(a.y, b[c].y, s);
                s = fmaf(a.z, b[c].z, s);
                acc[r * Cols + c] = fmaf(a.w, b[c].w, s);
            }
        }
    }
}

// One row and one column, for one or two matrices with the same input. Warps
// split K into `parts` of 1024. Reading the input in place costs less than
// packing it for one row.
template <typename W, uint Matrices>
__device__ __forceinline__ bool one_row(const W *const (&w)[Matrices], const float *x, uint k, uint n, uint parts,
                                        uint &col, float (&total)[Matrices]) {
    __shared__ float sums[8][Matrices];
    const uint warp = threadIdx.x / 32, lane = threadIdx.x % 32, part = warp % parts;
    const uint blocks = (k + 31) / 32;
    col = blockIdx.x * (blockDim.x / 32 / parts) + warp / parts;
#pragma unroll
    for (uint i = 0; i < Matrices; ++i) total[i] = 0.0f;
    for (uint first = 0; first < blocks; first += 32 * parts) {
        const uint block = first + part * 32 + lane;
        float acc[Matrices];
#pragma unroll
        for (uint i = 0; i < Matrices; ++i) acc[i] = 0.0f;
        if (col < n && block < blocks) {
            Weights<W> weights[Matrices];
            float4 in[8];
#pragma unroll
            for (uint i = 0; i < Matrices; ++i) weights[i].fetch(w[i], k, col, block);
#pragma unroll
            for (uint i = 0; i < 8; ++i) in[i] = four_of(x, block * 32 + i * 4, k);
#pragma unroll
            for (uint i = 0; i < Matrices; ++i) add_block<1, 1>(&weights[i], in, 1, 0, 1, &acc[i]);
        }
#pragma unroll
        for (uint i = 0; i < Matrices; ++i) {
            acc[i] = warp_sum(acc[i]);
            if (lane == 0) sums[warp][i] = acc[i];
        }
        __syncthreads();
#pragma unroll
        for (uint i = 0; i < Matrices; ++i)
            if (part == 0 && lane == 0)
                for (uint p = 0; p < parts; ++p) total[i] += sums[warp + p][i];
        if (first + 32 * parts < blocks) __syncthreads();
    }
    return col < n && part == 0 && lane == 0;
}
template <typename W>
__device__ __forceinline__ void mm_one(const W *w, const float *x, float *y, uint k, uint n, uint parts) {
    const W *const matrices[] = {w};
    uint col;
    float total[1];
    if (one_row<W, 1>(matrices, x, k, n, parts, col, total)) y[col] = total[0];
}

// Sixteen rows and four columns per warp. The input comes from mm_pack. The
// warps of a block read the same 1024 inputs at a time, which fit in L1, and
// neighboring blocks read the same weights, which then come from L2.
template <typename W>
__device__ __forceinline__ void mm_many(const W *w, const float4 *x, float *y, uint k, uint n, uint m) {
    const uint warp = threadIdx.x / 32, lane = threadIdx.x % 32;
    const uint col = (blockIdx.y * (blockDim.x / 32) + warp) * 4, row = blockIdx.x * 16;
    if (col >= n) return;
    const uint blocks = (k + 31) / 32;
    const u64 stride = u64((blocks + 31) / 32) * 256;
    x += row * stride + lane;
    float total[2] = {0.0f, 0.0f};
    for (uint block = lane; block < (blocks + 31) / 32 * 32; block += 32, x += 256) {
        float acc[64];
#pragma unroll
        for (uint i = 0; i < 64; ++i) acc[i] = 0.0f;
        if (block < blocks) {
            Weights<W> weights[4];
#pragma unroll
            for (uint c = 0; c < 4; ++c) weights[c].fetch(w, k, min(col + c, n - 1), block);
            add_block<16, 4>(weights, x, 32, stride, min(16u, m - row), acc);
        }
        fold<16>(acc, lane);
        fold<16>(acc + 32, lane);
        total[0] += acc[0];
        total[1] += acc[32];
    }
#pragma unroll
    for (uint half = 0; half < 2; ++half) {
        const uint r = row + half * 8 + lane / 4, c = col + lane % 4;
        if (r < m && c < n) y[u64(r) * n + c] = total[half];
    }
}

// C[16,8] += A[16,16] * B[16,8] on the tensor cores, with halves in A and B.
// Lane t holds words t % 4 (two values along K) and t % 4 + 4 of rows t / 4
// and t / 4 + 8 in A, and of column t / 4 in B.
__device__ __forceinline__ void tensor_product(float *c, const uint *a, const uint *b) {
#if __CUDA_ARCH__ >= 800
    asm("mma.sync.aligned.m16n8k16.row.col.f32.f16.f16.f32 {%0,%1,%2,%3},{%4,%5,%6,%7},{%8,%9},{%0,%1,%2,%3};"
        : "+f"(c[0]), "+f"(c[1]), "+f"(c[2]), "+f"(c[3])
        : "r"(a[0]), "r"(a[1]), "r"(a[2]), "r"(a[3]), "r"(b[0]), "r"(b[1]));
#else
#pragma unroll
    for (uint i = 0; i < 2; ++i)
        asm("mma.sync.aligned.m16n8k8.row.col.f32.f16.f16.f32 {%0,%1,%2,%3},{%4,%5},{%6},{%0,%1,%2,%3};"
            : "+f"(c[0]), "+f"(c[1]), "+f"(c[2]), "+f"(c[3])
            : "r"(a[2 * i]), "r"(a[2 * i + 1]), "r"(b[i]));
#endif
}

__device__ __forceinline__ uint two_halves(float low, float high) {
    return uint(float_to_half(low)) | uint(float_to_half(high)) << 16;
}

// For many rows. Tensor cores need inputs and weights rounded to halves, so
// these rows can't stand in for those of mm_one. A block owns 128 rows and 128
// columns, and a warp 32 rows and 64 columns. While a block multiplies 32
// values of K from shared memory, it loads the next 32. Columns of W start
// `stride` elements apart.
template <typename W>
__device__ __forceinline__ void mm_tensor(const W *w, u64 stride, const float *x, float *y, uint k, uint n, uint m) {
    // Eight values of K per element, in the order that the lanes read them.
    __shared__ uint4 xs[4][128], ws[4][128];
    const uint thread = threadIdx.x, warp = thread / 32, lane = thread % 32, blocks = (k + 31) / 32;
    const uint row = blockIdx.x * 128, col = blockIdx.y * 128;
    const uint warp_row = warp / 2 * 32, warp_col = warp % 2 * 64;
    Weights<W> weights;
    float4 in[4];
    const auto fetch = [&](uint block) {
        if (thread < 128) weights.fetch(w + min(col + thread, n - 1) * stride, k, 0, block);
#pragma unroll
        for (uint i = 0; i < 4; ++i)
            in[i] = four_of(x + u64(min(row + i / 2 * 64 + thread / 4, m - 1)) * k, block * 32 + thread % 4 * 8 + i % 2 * 4, k);
    };
    float acc[2][8][4];
#pragma unroll
    for (uint i = 0; i < 64; ++i) acc[i / 32][i / 4 % 8][i % 4] = 0.0f;
    fetch(0);
    for (uint block = 0; block < blocks; ++block) {
#pragma unroll
        for (uint i = 0; i < 2; ++i) {
            const float4 a = in[2 * i], b = in[2 * i + 1];
            xs[thread % 4][i * 64 + thread / 4] =
                make_uint4(two_halves(a.x, a.y), two_halves(a.z, a.w), two_halves(b.x, b.y), two_halves(b.z, b.w));
        }
        if (thread < 128) {
            weights.prepare();
#pragma unroll
            for (uint i = 0; i < 4; ++i) {
                const float4 a = weights.four(2 * i), b = weights.four(2 * i + 1);
                ws[i][thread] = make_uint4(two_halves(a.x, a.y), two_halves(a.z, a.w), two_halves(b.x, b.y), two_halves(b.z, b.w));
            }
        }
        __syncthreads();
        if (block + 1 < blocks) fetch(block + 1);
        if (row + warp_row < m) {
#pragma unroll
            for (uint i = 0; i < 4; i += 2) {
                uint a[2][4], b[2];
#pragma unroll
                for (uint j = 0; j < 8; ++j)
                    a[j / 4][j % 4] = ((const uint *)&xs[i + j % 4 / 2][warp_row + j / 4 * 16 + j % 2 * 8 + lane / 4])[lane % 4];
#pragma unroll
                for (uint c = 0; c < 8; ++c) {
#pragma unroll
                    for (uint j = 0; j < 2; ++j) b[j] = ((const uint *)&ws[i + j][warp_col + c * 8 + lane / 4])[lane % 4];
                    tensor_product(acc[0][c], a[0], b);
                    tensor_product(acc[1][c], a[1], b);
                }
            }
        }
        __syncthreads();
    }
#pragma unroll
    for (uint i = 0; i < 64; ++i) {
        const uint r = row + warp_row + i / 32 * 16 + i % 4 / 2 * 8 + lane / 4;
        const uint c = col + warp_col + i / 4 % 8 * 8 + lane % 4 * 2 + i % 2;
        if (r < m && c < n) y[u64(r) * n + c] = acc[i / 32][i / 4 % 8][i % 4];
    }
}

#define PRODUCTS(TYPE, W) \
    extern "C" __global__ void mm_tensor_##TYPE(const W *w, const float *x, float *y, uint k, uint n, uint m) { \
        mm_tensor<W>(w, sizeof(W) == sizeof(Q8) ? k / 32 : k, x, y, k, n, m); \
    } \
    extern "C" __global__ void mm_one_##TYPE(const W *w, const float *x, float *y, uint k, uint n, uint parts) { \
        mm_one<W>(w, x, y, k, n, parts); \
    } \
    extern "C" __global__ void mm_many_##TYPE(const W *w, const float4 *x, float *y, uint k, uint n, uint m) { \
        mm_many<W>(w, x, y, k, n, m); \
    }
PRODUCTS(q8, Q8)
PRODUCTS(f16, Half)
PRODUCTS(f32, float)

__device__ __forceinline__ float warp_max(float v) {
#pragma unroll
    for (uint d = 16; d; d >>= 1) v = fmaxf(v, __shfl_xor_sync(~0u, v, d));
    return v;
}
// `partial` holds one shared float per warp.
__device__ __forceinline__ float block_sum(float v, float *partial) {
    const uint lane = threadIdx.x % 32;
    v = warp_sum(v);
    __syncthreads();
    if (lane == 0) partial[threadIdx.x / 32] = v;
    __syncthreads();
    return warp_sum(lane < blockDim.x / 32 ? partial[lane] : 0.0f);
}
__device__ __forceinline__ float dot(float4 a, float4 b) {
    return fmaf(a.w, b.w, fmaf(a.z, b.z, fmaf(a.y, b.y, a.x * b.x)));
}

// Encoder. Abramowitz & Stegun 7.1.26, the erf GELU used on Metal.
__device__ __forceinline__ float gelu(float x) {
    const float scaled = 0.7071067811865475f * x, z = fabsf(scaled);
    const float t = 1.0f / (1.0f + 0.3275911f * z);
    const float poly = ((((1.061405429f * t - 1.453152027f) * t + 1.421413741f) * t - 0.284496736f) * t
                        + 0.254829592f) * t;
    return 0.5f * x * (1.0f + copysignf(1.0f - poly * expf(-z * z), scaled));
}

// Each chunk is an independent [frequency, time] image, padded with zeros on
// all sides. Unsigned wraparound also excludes positions before the start.
extern "C" __global__ void enc_conv0(const float *mel, const float *w, const float *bias, float *y,
                                     uint channels, uint width, uint bins, uint frames, uint first) {
    const uint c = blockIdx.x * 128 + threadIdx.x, time = blockIdx.y, z = blockIdx.z;
    if (c >= channels) return;
    const uint height = (bins + 1) / 2, chunk = first + z / height;
    float sum = 0.0f;
    for (uint j = 0; j < 9; ++j) {
        const uint f = 2 * (z % height) + j / 3 - 1, t = 2 * time + j % 3 - 1;
        const uint frame = chunk * width + t;
        if (f < bins && t < width && frame < frames) sum = fmaf(mel[f * frames + frame], w[c * 9 + j], sum);
    }
    y[(z * ((width + 1) / 2) + time) * channels + c] = gelu(sum + bias[c]);
}

// [chunk, frequency, time, channel] to rows of [channel, kernel_y, kernel_x].
extern "C" __global__ void enc_im2col(const float *x, float *patch, uint channels, uint width, uint height) {
    const uint c = blockIdx.x * 128 + threadIdx.x, time = blockIdx.y, z = blockIdx.z;
    if (c >= channels) return;
    const uint rows = (height + 1) / 2, chunk = z / rows;
    const uint out = (z * ((width + 1) / 2) + time) * channels + c;
    for (uint j = 0; j < 9; ++j) {
        const uint f = 2 * (z % rows) + j / 3 - 1, t = 2 * time + j % 3 - 1;
        patch[out * 9 + j] = f < height && t < width ? x[((chunk * height + f) * width + t) * channels + c] : 0.0f;
    }
}

// The input column of conv_out is channel * downsampled_bins + frequency.
extern "C" __global__ void enc_flatten(const float *x, const float *bias, float *flat,
                                       uint channels, uint width, uint height) {
    const uint c = blockIdx.x * 128 + threadIdx.x, time = blockIdx.y, z = blockIdx.z;
    if (c >= channels) return;
    const uint row = z / height * width + time;
    flat[(row * channels + c) * height + z % height] = gelu(x[(z * width + time) * channels + c] + bias[c]);
}

extern "C" __global__ void enc_bias(float *x, const float *bias, uint n, uint period, uint activate) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    const float v = x[i] + bias[i % period];
    x[i] = activate ? gelu(v) : v;
}

extern "C" __global__ void enc_residual(float *x, const float *delta, const float *bias, uint n, uint period) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) x[i] += delta[i] + bias[i % period];
}

// One block per row, with a second pass for the centered variance.
__device__ __forceinline__ void layer_norm(const float4 *x, const float4 *weight, const float4 *bias, float4 *y, uint size) {
    __shared__ float partial[32];
    const uint width = size / 4;
    x += u64(blockIdx.x) * width;
    y += u64(blockIdx.x) * width;
    float sum = 0.0f;
    for (uint j = threadIdx.x; j < width; j += blockDim.x) sum += x[j].x + x[j].y + x[j].z + x[j].w;
    const float mean = block_sum(sum, partial) / float(size);
    float squares = 0.0f;
    for (uint j = threadIdx.x; j < width; j += blockDim.x) {
        const float4 a = x[j], b = make_float4(a.x - mean, a.y - mean, a.z - mean, a.w - mean);
        squares += dot(b, b);
    }
    const float scale = rsqrtf(block_sum(squares, partial) / float(size) + 1e-5f);
    for (uint j = threadIdx.x; j < width; j += blockDim.x) {
        const float4 a = x[j], w = weight[j], b = bias[j];
        y[j] = make_float4(fmaf((a.x - mean) * scale, w.x, b.x), fmaf((a.y - mean) * scale, w.y, b.y),
                           fmaf((a.z - mean) * scale, w.z, b.z), fmaf((a.w - mean) * scale, w.w, b.w));
    }
}
extern "C" __global__ void enc_norm(const float4 *x, const float4 *weight, const float4 *bias, float4 *y, uint size) {
    layer_norm(x, weight, bias, y, size);
}

// Attention. Most kernels give a warp one query of one head and stream 32 keys
// at a time with online softmax, so a row does not depend on the others in its
// batch.
// Several warps can share a query by taking turns at those groups of keys.
// Keys and values of a head span 256 bytes: 64 floats or 128 halves.
struct alignas(8) Half4 { unsigned short v[4]; };
struct alignas(4) Half2 { unsigned short v[2]; };
struct alignas(8) Float2 { float v[2]; };
__device__ __forceinline__ void unpack(Half4 a, float *out) {
    for (uint i = 0; i < 4; ++i) out[i] = half_to_float(a.v[i]);
}
__device__ __forceinline__ void unpack(Half2 a, float *out) {
    for (uint i = 0; i < 2; ++i) out[i] = half_to_float(a.v[i]);
}
__device__ __forceinline__ void unpack(Float2 a, float *out) {
    for (uint i = 0; i < 2; ++i) out[i] = a.v[i];
}
__device__ __forceinline__ void unpack(float4 a, float *out) {
    out[0] = a.x;
    out[1] = a.y;
    out[2] = a.z;
    out[3] = a.w;
}
// Three or five halves are only 2-byte aligned.
template <uint N> struct Halves { unsigned short v[N]; };
template <uint N> __device__ __forceinline__ void unpack(Halves<N> a, float *out) {
    for (uint i = 0; i < N; ++i) out[i] = half_to_float(a.v[i]);
}

// Keys and values start at the head, and `query` holds this lane's channels.
// `stride` counts elements of T per row. `score(key, dot)` scales the product,
// and -FLT_MAX leaves a key out.
// The result is `acc` over `total`, both relative to exp(`peak`).
template <typename T, uint Width, typename Score>
__device__ __forceinline__ void attend(const float (&query)[Width], const T *keys, const T *values, uint stride,
                                       uint begin, uint end, Score score_of, uint parts,
                                       float (&acc)[Width], float &peak, float &total) {
    const uint lane = threadIdx.x % 32;
    peak = -FLT_MAX / 2;
    total = 0.0f;
    for (uint i = 0; i < Width; ++i) acc[i] = 0.0f;
    for (uint start = begin; start < end; start += parts * 32) {
        const uint n = min(32u, end - start);
        // Request all 32 rows before using any. Masked rows repeat the last.
        T row[32];
        float p[32], v[Width];
#pragma unroll
        for (uint t = 0; t < 32; ++t) row[t] = keys[u64(min(start + t, end - 1)) * stride + lane];
#pragma unroll
        for (uint t = 0; t < 32; ++t) {
            unpack(row[t], v);
            p[t] = 0.0f;
#pragma unroll
            for (uint i = 0; i < Width; ++i) p[t] = fmaf(v[i], query[i], p[t]);
        }
        fold<16>(p, lane);
        const float score = lane < n ? score_of(start + lane, p[0]) : -FLT_MAX;
        const float top = warp_max(fmaxf(peak, score));
        const float factor = expf(peak - top), w = lane < n ? expf(score - top) : 0.0f;
        for (uint i = 0; i < Width; ++i) acc[i] *= factor;
#pragma unroll
        for (uint t = 0; t < 32; ++t) row[t] = values[u64(min(start + t, end - 1)) * stride + lane];
#pragma unroll
        for (uint t = 0; t < 32; ++t) {
            const float share = __shfl_sync(~0u, w, t);
            unpack(row[t], v);
#pragma unroll
            for (uint i = 0; i < Width; ++i) acc[i] = fmaf(v[i], share, acc[i]);
        }
        total = fmaf(total, factor, warp_sum(w));
        peak = top;
    }
}

template <uint Width> __device__ __forceinline__ void load_query(const float *q, float (&query)[Width]) {
    for (uint i = 0; i < Width; ++i) query[i] = q[threadIdx.x % 32 * Width + i];
}

// 64-channel heads. Every row attends to all rows, on the tensor cores with
// inputs rounded to halves. A block owns 128 queries of one head and a warp 16,
// again with online softmax, over 64 keys at a time. While a block works on
// some keys, it loads the next.
extern "C" __global__ void enc_attention(const float *q, const float *k, const float *v, float *y, uint rows, uint d) {
    // Pairs of channels by key, and pairs of keys by channel.
    __shared__ uint ks[64][32], vs[64][32];
    const uint thread = threadIdx.x, lane = thread % 32, head = blockIdx.x * 64;
    const uint first = blockIdx.y * 128 + thread / 32 * 16;
    // Lane t holds words t % 4 and t % 4 + 4 of rows t / 4 and t / 4 + 8.
    const uint own[2] = {first + lane / 4, first + lane / 4 + 8};
    uint query[4][4];
#pragma unroll
    for (uint i = 0; i < 16; ++i) {
        const float *at = q + u64(min(own[i % 2], rows - 1)) * d + head + i / 4 * 16 + i % 4 / 2 * 8 + lane % 4 * 2;
        query[i / 4][i % 4] = two_halves(at[0], at[1]);
    }
    float4 key[4], value[4];
    const auto fetch = [&](uint start) {
#pragma unroll
        for (uint i = 0; i < 4; ++i) {
            key[i] = *(const float4 *)(k + u64(min(start + thread / 4, rows - 1)) * d + head + thread % 4 * 16 + i * 4);
            value[i] = *(const float4 *)(v + u64(min(start + thread / 8 * 2 + i / 2, rows - 1)) * d + head + thread % 8 * 8 + i % 2 * 4);
        }
    };
    float acc[8][4], peak[2] = {-FLT_MAX / 2, -FLT_MAX / 2}, total[2] = {0.0f, 0.0f};
#pragma unroll
    for (uint i = 0; i < 32; ++i) acc[i / 4][i % 4] = 0.0f;
    fetch(0);
    for (uint start = 0; start < rows; start += 64) {
#pragma unroll
        for (uint i = 0; i < 4; ++i) {
            ks[thread / 4][thread % 4 * 8 + i * 2] = two_halves(key[i].x, key[i].y);
            ks[thread / 4][thread % 4 * 8 + i * 2 + 1] = two_halves(key[i].z, key[i].w);
        }
#pragma unroll
        for (uint i = 0; i < 2; ++i) {
            const float4 a = value[i], b = value[i + 2];
            const uint channel = thread % 8 * 8 + i * 4, pair = thread / 8;
            vs[channel][pair] = two_halves(a.x, b.x);
            vs[channel + 1][pair] = two_halves(a.y, b.y);
            vs[channel + 2][pair] = two_halves(a.z, b.z);
            vs[channel + 3][pair] = two_halves(a.w, b.w);
        }
        __syncthreads();
        if (start + 64 < rows) fetch(start + 64);
        if (first < rows) {
            float score[8][4], top[2] = {peak[0], peak[1]};
#pragma unroll
            for (uint n = 0; n < 8; ++n) {
#pragma unroll
                for (uint i = 0; i < 4; ++i) score[n][i] = 0.0f;
#pragma unroll
                for (uint i = 0; i < 4; ++i) {
                    const uint pairs[2] = {ks[n * 8 + lane / 4][i * 8 + lane % 4], ks[n * 8 + lane / 4][i * 8 + 4 + lane % 4]};
                    tensor_product(score[n], query[i], pairs);
                }
#pragma unroll
                for (uint i = 0; i < 4; ++i) {
                    const bool live = start + n * 8 + lane % 4 * 2 + i % 2 < rows;
                    score[n][i] = live ? score[n][i] * 0.125f : -FLT_MAX;
                    top[i / 2] = fmaxf(top[i / 2], score[n][i]);
                }
            }
            // The four lanes with the same t / 4 share their rows.
            float sum[2] = {0.0f, 0.0f}, factor[2];
#pragma unroll
            for (uint r = 0; r < 2; ++r) {
                top[r] = fmaxf(top[r], __shfl_xor_sync(~0u, top[r], 1));
                top[r] = fmaxf(top[r], __shfl_xor_sync(~0u, top[r], 2));
                factor[r] = expf(peak[r] - top[r]);
                peak[r] = top[r];
            }
            uint weight[8][2];
#pragma unroll
            for (uint i = 0; i < 16; ++i) {
                const uint n = i / 2, r = i % 2;
                const float low = expf(score[n][r * 2] - top[r]), high = expf(score[n][r * 2 + 1] - top[r]);
                weight[n][r] = two_halves(low, high);
                // Add what the product uses, so equal values keep their bits.
                sum[r] += half_to_float((unsigned short)weight[n][r]) + half_to_float((unsigned short)(weight[n][r] >> 16));
            }
#pragma unroll
            for (uint r = 0; r < 2; ++r) {
                sum[r] += __shfl_xor_sync(~0u, sum[r], 1);
                sum[r] += __shfl_xor_sync(~0u, sum[r], 2);
                total[r] = fmaf(total[r], factor[r], sum[r]);
            }
#pragma unroll
            for (uint n = 0; n < 8; ++n) {
#pragma unroll
                for (uint i = 0; i < 4; ++i) acc[n][i] *= factor[i / 2];
#pragma unroll
                for (uint i = 0; i < 4; ++i) {
                    const uint weights[4] = {weight[2 * i][0], weight[2 * i][1], weight[2 * i + 1][0], weight[2 * i + 1][1]};
                    const uint pairs[2] = {vs[n * 8 + lane / 4][i * 8 + lane % 4], vs[n * 8 + lane / 4][i * 8 + 4 + lane % 4]};
                    tensor_product(acc[n], weights, pairs);
                }
            }
        }
        __syncthreads();
    }
#pragma unroll
    for (uint i = 0; i < 32; ++i) {
        const uint r = i % 4 / 2;
        if (own[r] < rows) y[u64(own[r]) * d + head + i / 4 * 8 + lane % 4 * 2 + i % 2] = acc[i / 4][i % 4] / total[r];
    }
}

// 128-channel heads over a cache of halves. Row r attends to 0..past + r.
constexpr float HEAD_128 = 0.08838834764831845f;
extern "C" __global__ void dec_attention(const float *q, const Half4 *keys, const Half4 *values, float *out,
                                         uint heads, uint kv_heads, uint rows, uint past) {
    const uint row = blockIdx.y * (blockDim.x / 32) + threadIdx.x / 32, head = blockIdx.x;
    if (row >= rows) return;
    const u64 at = (u64(row) * heads + head) * 128;
    const uint kv = head / (heads / kv_heads) * 32;
    float query[4], acc[4], peak, total;
    load_query(q + at, query);
    attend(query, keys + kv, values + kv, kv_heads * 32, 0, past + row + 1,
           [](uint, float x) { return x * HEAD_128; }, 1, acc, peak, total);
    for (uint i = 0; i < 4; ++i) out[at + threadIdx.x % 32 * 4 + i] = acc[i] / total;
}

// The same for few rows, with the eight warps of a block on one query. The
// result lands in the first warp, which returns true.
template <typename T, uint Width, typename Score>
__device__ __forceinline__ bool attend_split(const float (&query)[Width], const T *keys, const T *values, uint stride,
                                             uint end, Score score_of, float (&acc)[Width]) {
    __shared__ float parts[8][32 * Width], peaks[8], totals[8];
    const uint part = threadIdx.x / 32, lane = threadIdx.x % 32;
    float peak, total;
    attend(query, keys, values, stride, part * 32, end, score_of, 8, acc, peak, total);
    for (uint i = 0; i < Width; ++i) parts[part][lane * Width + i] = acc[i];
    if (lane == 0) {
        peaks[part] = peak;
        totals[part] = total;
    }
    __syncthreads();
    if (part) return false;
    float top = peaks[0];
    for (uint p = 1; p < 8; ++p) top = fmaxf(top, peaks[p]);
    total = 0.0f;
    for (uint i = 0; i < Width; ++i) acc[i] = 0.0f;
    for (uint p = 0; p < 8; ++p) {
        const float factor = expf(peaks[p] - top);
        total = fmaf(totals[p], factor, total);
        for (uint i = 0; i < Width; ++i) acc[i] = fmaf(parts[p][lane * Width + i], factor, acc[i]);
    }
    for (uint i = 0; i < Width; ++i) acc[i] /= total;
    return true;
}

extern "C" __global__ void dec_step(const float *q, const Half4 *keys, const Half4 *values, float *out,
                                    uint heads, uint kv_heads, uint rows, uint past) {
    const uint row = blockIdx.y, head = blockIdx.x, lane = threadIdx.x % 32;
    const u64 at = (u64(row) * heads + head) * 128;
    const uint kv = head / (heads / kv_heads) * 32;
    float query[4], acc[4];
    load_query(q + at, query);
    if (!attend_split(query, keys + kv, values + kv, kv_heads * 32, past + row + 1,
                      [](uint, float x) { return x * HEAD_128; }, acc)) return;
    for (uint i = 0; i < 4; ++i) out[at + lane * 4 + i] = acc[i];
}

// Decoder. Kind is the GGML type of the embedding table.
extern "C" __global__ void dec_embed(const uint *ids, const void *table, float *x, uint width, uint kind) {
    const uint col = blockIdx.x * blockDim.x + threadIdx.x, row = blockIdx.y;
    if (col >= width) return;
    const u64 i = u64(ids[row]) * width + col;
    float v;
    if (kind == 8) {
        const Q8 &b = ((const Q8 *)table)[i / 32];
        v = half_to_float(b.d) * float(b.q[i % 32]);
    } else {
        v = kind == 1 ? half_to_float(((const Half *)table)[i].v) : ((const float *)table)[i];
    }
    x[u64(row) * width + col] = v;
}

extern "C" __global__ void dec_copy(const float4 *src, float4 *dst, uint n) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) dst[i] = src[i];
}

// One float4 per thread. Adds the residual before the next normalization.
extern "C" __global__ void dec_rms(float4 *x, const float4 *residual, const float4 *weight, float4 *out,
                                   uint width, float eps, uint add) {
    __shared__ float partial[32];
    const u64 i = u64(blockIdx.x) * (width / 4) + threadIdx.x;
    float4 a = x[i];
    if (add) {
        const float4 r = residual[i];
        a = make_float4(a.x + r.x, a.y + r.y, a.z + r.z, a.w + r.w);
        x[i] = a;
    }
    const float scale = rsqrtf(block_sum(dot(a, a), partial) / float(width) + eps);
    const float4 w = weight[threadIdx.x];
    out[i] = make_float4(a.x * scale * w.x, a.y * scale * w.y, a.z * scale * w.z, a.w * scale * w.w);
}

// One warp normalizes and rotates one 128-wide Q or K head. Qwen's temporal,
// height and width positions coincide for ASR, so RoPE pairs the two halves.
extern "C" __global__ void dec_heads(float4 *q, const float4 *k, const float4 *v, const float4 *wq, const float4 *wk,
                                     Half4 *keys, Half4 *values, uint heads, uint kv_heads, uint rows, uint past,
                                     float eps, float theta) {
    const uint lane = threadIdx.x, row = blockIdx.y;
    const bool query = blockIdx.x < heads;
    const uint head = query ? blockIdx.x : blockIdx.x - heads;
    const u64 i = (u64(row) * (query ? heads : kv_heads) + head) * 32 + lane;
    const float4 a = query ? q[i] : k[i], w = query ? wq[lane] : wk[lane];
    const float scale = rsqrtf(warp_sum(dot(a, a)) / 128.0f + eps);
    const uint pos = past + row;
    const auto rotated = [&](float x, uint j) {
        const float other = __shfl_xor_sync(~0u, x, 16);
        const float angle = float(pos) * powf(theta, float(lane % 16 * 4 + j) * (-2.0f / 128.0f));
        return fmaf(x, cosf(angle), (lane < 16 ? -other : other) * sinf(angle));
    };
    const float4 r = make_float4(rotated(a.x * scale * w.x, 0), rotated(a.y * scale * w.y, 1),
                                 rotated(a.z * scale * w.z, 2), rotated(a.w * scale * w.w, 3));
    if (query) {
        q[i] = r;
        return;
    }
    const float4 b = v[i];
    const u64 dst = (u64(pos) * kv_heads + head) * 32 + lane;
    keys[dst] = {{float_to_half(r.x), float_to_half(r.y), float_to_half(r.z), float_to_half(r.w)}};
    values[dst] = {{float_to_half(b.x), float_to_half(b.y), float_to_half(b.z), float_to_half(b.w)}};
}

__device__ __forceinline__ float swiglu(float gate, float up) { return gate / (1.0f + expf(-gate)) * up; }

extern "C" __global__ void dec_swiglu(float4 *gate, const float4 *up, uint n) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    const float4 g = gate[i], u = up[i];
    gate[i] = make_float4(swiglu(g.x, u.x), swiglu(g.y, u.y), swiglu(g.z, u.z), swiglu(g.w, u.w));
}

// Both one-row projections and SwiGLU.
extern "C" __global__ void dec_gate_pair(const Q8 *gate, const Q8 *up, const float *x, float *out,
                                         uint k, uint n, uint parts) {
    const Q8 *const matrices[] = {gate, up};
    uint col;
    float total[2];
    if (one_row<Q8, 2>(matrices, x, k, n, parts, col, total)) out[col] = swiglu(total[0], total[1]);
}

// The first of equal maxima wins.
__device__ __forceinline__ void warp_first_max(float &best, uint &index) {
#pragma unroll
    for (uint d = 16; d; d >>= 1) {
        const float v = __shfl_xor_sync(~0u, best, d);
        const uint i = __shfl_xor_sync(~0u, index, d);
        if (v > best || (v == best && i < index)) { best = v; index = i; }
    }
}
extern "C" __global__ void dec_argmax(const float *logits, uint *ids, uint vocab) {
    __shared__ float maxima[32];
    __shared__ uint indices[32];
    logits += u64(blockIdx.x) * vocab;
    const uint t = threadIdx.x, lane = t % 32;
    uint index = t < vocab ? t : 0;
    float best = logits[index];
    for (uint i = t + blockDim.x; i < vocab; i += blockDim.x)
        if (logits[i] > best) { best = logits[i]; index = i; }
    warp_first_max(best, index);
    if (lane == 0) { maxima[t / 32] = best; indices[t / 32] = index; }
    __syncthreads();
    if (t >= 32) return;
    best = maxima[lane < blockDim.x / 32 ? lane : 0];
    index = indices[lane < blockDim.x / 32 ? lane : 0];
    warp_first_max(best, index);
    if (lane == 0) ids[blockIdx.x] = index;
}

// Conformers of Parakeet and Cohere. Images are [time, frequency, channel].
// Unsigned wraparound also excludes positions before the start.
extern "C" __global__ void pk_patch(const float *mel, float *patch, uint bins, uint frames, uint stride, uint start) {
    const uint col = blockIdx.x * blockDim.x + threadIdx.x, row = blockIdx.y;
    if (col >= bins / 2) return;
    const u64 pixel = u64(row) * (bins / 2) + col;
    for (uint j = 0; j < 9; ++j) {
        const uint t = 2 * row + j / 3 - 1, f = 2 * col + j % 3 - 1;
        patch[pixel * 9 + j] = t < frames && f < bins ? mel[u64(f) * stride + start + t] : 0.0f;
    }
}

__device__ __forceinline__ float silu(float x) { return x / (1.0f + expf(-x)); }

// Depthwise 3x3 convolution with stride two, after the bias and activation of
// the previous one. Rows from `frames` up to `extent` are zero before the bias.
template <typename Activation>
__device__ __forceinline__ void spatial(const float *x, const float *previous_bias, const float *w, const float *bias,
                                        float *y, uint channels, uint bins, uint frames, uint extent, Activation activate) {
    const uint c = blockIdx.x * blockDim.x + threadIdx.x;
    if (c >= channels) return;
    float sum = 0.0f;
    for (uint j = 0; j < 9; ++j) {
        const uint t = 2 * blockIdx.z + j / 3 - 1, f = 2 * blockIdx.y + j % 3 - 1;
        if (t < extent && f < bins)
            sum = fmaf(activate((t < frames ? x[(u64(t) * bins + f) * channels + c] : 0.0f) + previous_bias[c]), w[9 * c + j], sum);
    }
    y[(u64(blockIdx.z) * (bins / 2) + blockIdx.y) * channels + c] = sum + bias[c];
}
extern "C" __global__ void pk_spatial(const float *x, const float *previous_bias, const float *w, const float *bias,
                                      float *y, uint channels, uint bins, uint frames, uint extent) {
    spatial(x, previous_bias, w, bias, y, channels, bins, frames, extent, [](float v) { return fmaxf(0.0f, v); });
}
extern "C" __global__ void co_spatial(const float *x, const float *previous_bias, const float *w, const float *bias,
                                      float *y, uint channels, uint bins, uint frames) {
    spatial(x, previous_bias, w, bias, y, channels, bins, frames, frames, [](float v) { return silu(v); });
}

template <typename Activation>
__device__ __forceinline__ void flatten(const float *x, const float *bias, float *flat, uint channels, uint bins,
                                        uint skip, Activation activate) {
    const uint c = blockIdx.x * blockDim.x + threadIdx.x;
    if (c >= channels) return;
    const u64 pixel = u64(blockIdx.z + skip) * bins + blockIdx.y;
    flat[(u64(blockIdx.z) * channels + c) * bins + blockIdx.y] = activate(x[pixel * channels + c] + bias[c]);
}
extern "C" __global__ void pk_flatten(const float *x, const float *bias, float *flat, uint channels, uint bins, uint skip) {
    flatten(x, bias, flat, channels, bins, skip, [](float v) { return fmaxf(0.0f, v); });
}
extern "C" __global__ void co_flatten(const float *x, const float *bias, float *flat, uint channels, uint bins, uint skip) {
    flatten(x, bias, flat, channels, bins, skip, [](float v) { return silu(v); });
}

extern "C" __global__ void pk_scale(float *x, uint n, float scale) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) x[i] *= scale;
}

extern "C" __global__ void pk_silu(float *x, const float *bias, uint n, uint period) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) x[i] = silu(x[i] + bias[i % period]);
}

extern "C" __global__ void pk_residual(float *x, const float *delta, const float *bias, uint n, uint period, float scale) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) x[i] += (delta[i] + bias[i % period]) * scale;
}

// The padding mask belongs after GLU. The convolution and the rest of the
// block still compute the rows past `valid`.
extern "C" __global__ void pk_glu(const float *x, const float *bias, float *y, uint d, uint valid) {
    const uint col = blockIdx.x * blockDim.x + threadIdx.x, row = blockIdx.y;
    if (col >= d) return;
    const u64 a = u64(row) * 2 * d + col;
    const float gate = x[a] + bias[col], value = x[a + d] + bias[col + d];
    y[u64(row) * d + col] = row < valid ? gate * (1.0f / (1.0f + expf(-value))) : 0.0f;
}

extern "C" __global__ void pk_temporal(const float *x, const float *w, const float *bias, const float *scale, float *y,
                                       uint d, uint rows, uint taps) {
    const uint col = blockIdx.x * blockDim.x + threadIdx.x, row = blockIdx.y;
    if (col >= d) return;
    float sum = 0.0f;
    for (uint j = 0; j < taps; ++j) {
        const uint t = row + j - taps / 2;
        if (t < rows) sum = fmaf(x[u64(t) * d + col], w[col * taps + j], sum);
    }
    // Keep the rounding between the two batch-norm operations.
    y[u64(row) * d + col] = (sum + bias[col]) * scale[col];
}

__device__ __forceinline__ float to_half_and_back(float x) { return half_to_float(float_to_half(x)); }
__device__ __forceinline__ float4 to_half_and_back(float4 a) {
    return make_float4(to_half_and_back(a.x), to_half_and_back(a.y), to_half_and_back(a.z), to_half_and_back(a.w));
}
__device__ __forceinline__ float4 add(float4 a, float4 b) {
    return make_float4(a.x + b.x, a.y + b.y, a.z + b.z, a.w + b.w);
}

// Split Q + u (content) and Q + v (position) before rounding. The latter goes
// to head-major order for its own product. Rows past the end are zero.
extern "C" __global__ void pk_qkv(const float4 *raw, const float4 *qb, const float4 *kb, const float4 *vb,
                                  const float4 *u, const float4 *v, float4 *qkv, float4 *relative,
                                  uint rows, uint d, uint padded, uint kind) {
    const uint width = d / 4, col = blockIdx.x * 32 + threadIdx.x, row = blockIdx.y;
    const u64 pos = u64(row) * width + col, plane = u64(rows) * width, size = u64(padded) * width;
    if (row >= rows) {
        qkv[pos] = qkv[size + pos] = qkv[2 * size + pos] = make_float4(0.0f, 0.0f, 0.0f, 0.0f);
        return;
    }
    const float4 q = add(raw[pos], qb[col]), key = add(raw[plane + pos], kb[col]), value = add(raw[2 * plane + pos], vb[col]);
    relative[(u64(blockIdx.x) * rows + row) * 32 + threadIdx.x] = add(q, v[col]);
    qkv[pos] = to_half_and_back(add(q, u[col]));
    qkv[size + pos] = kind ? to_half_and_back(key) : key;
    qkv[2 * size + pos] = kind ? to_half_and_back(value) : value;
}

extern "C" __global__ void pk_positions(const float4 *x, float4 *y, uint count) {
    y[(u64(blockIdx.x) * count + blockIdx.y) * 32 + threadIdx.x] = x[(u64(blockIdx.y) * gridDim.x + blockIdx.x) * 32 + threadIdx.x];
}

// Scores of each row against every relative offset, one head per grid.z.
// Skips tiles that no pair of rows can reach.
extern "C" __global__ void pk_relative(const float *pos, const float *query, float *scores,
                                       uint rows, uint d, uint start, uint count) {
    const uint first = (blockIdx.x + blockIdx.y) * 128, radius = count / 2, head = start + blockIdx.z;
    if (first >= rows + radius || first + 254 < radius) return;
    mm_tensor(pos + head * 128, d, query + u64(head) * rows * 128, scores + u64(blockIdx.z) * rows * count, 128, count, rows);
}

// Relative attention over 128-channel heads. Both axes exclude rows past
// `valid`, and with chunks a query sees its own chunk and part of its neighbors.
extern "C" __global__ void pk_attention(const float *qkv, const float *rel, float *y, uint rows, uint d, uint start,
                                        uint valid, uint left, uint chunk, uint right, uint radius) {
    const uint row = blockIdx.y * (blockDim.x / 32) + threadIdx.x / 32, lane = threadIdx.x % 32;
    if (row >= rows) return;
    const u64 plane = u64((rows + 7) / 8 * 8) * d, at = u64(row) * d + (start + blockIdx.x) * 128;
    uint begin = row > radius ? row - radius : 0, end = min(valid, row + radius + 1);
    if (chunk) {
        const uint own = row / chunk * chunk;
        begin = max(begin, own > left ? own - left : 0);
        end = min(end, own + chunk + right);
    }
    if (row >= valid) end = 0;
    rel += (u64(blockIdx.x) * rows + row) * (2 * radius + 1) + radius - row;
    float query[4], acc[4], peak, total;
    load_query(qkv + at, query);
    const float4 *keys = (const float4 *)(qkv + plane) + (start + blockIdx.x) * 32;
    attend(query, keys, keys + plane / 4, d / 4, begin, end, [&](uint key, float x) {
        const float mask = to_half_and_back(rel[key] * HEAD_128);
        // The reference fuses the scale and mask only for short inputs. The
        // compiler never merges __fmul_rn into an addition.
        return rows < 20 ? fmaf(x, HEAD_128, mask) : __fmul_rn(x, HEAD_128) + mask;
    }, 1, acc, peak, total);
    for (uint i = 0; i < 4; ++i) y[at + lane * 4 + i] = total == 0.0f ? 0.0f : acc[i] / total;
}

extern "C" __global__ void co_swiglu(float *gate, const float *up, const float *gate_bias, const float *up_bias,
                                     uint n, uint period) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) gate[i] = silu(gate[i] + gate_bias[i % period]) * (up[i] + up_bias[i % period]);
}

__device__ __forceinline__ void store(Half *p, float v) { p->v = float_to_half(v); }
__device__ __forceinline__ void store(float *p, float v) { *p = v; }

// One warp per head and row, for any head width divisible by 32. RMS
// normalization, then rotation of the first half of the head against the
// second. A zero theta leaves the positions out. Rows past the end are zero.
template <typename T>
__device__ __forceinline__ void normalize_heads(const float *x, const float *weight, T *out, uint dim, uint heads,
                                                uint rows, float eps, float theta) {
    const uint lane = threadIdx.x, row = blockIdx.y, half = dim / 2;
    const u64 start = (u64(row) * heads + blockIdx.x) * dim;
    const bool live = row < rows;
    float sum = 0.0f;
    for (uint i = lane; i < dim && live; i += 32) sum += x[start + i] * x[start + i];
    const float scale = rsqrtf(warp_sum(sum) / float(dim) + eps);
    for (uint i = lane; i < half; i += 32) {
        float a = 0.0f, b = 0.0f;
        if (live) {
            const float low = x[start + i] * scale * weight[i], high = x[start + i + half] * scale * weight[i + half];
            const float angle = theta > 0.0f ? float(row) * powf(theta, float(2 * i) * (-1.0f / float(dim))) : 0.0f;
            const float c = cosf(angle), s = sinf(angle);
            a = low * c - high * s;
            b = high * c + low * s;
        }
        store(out + start + i, a);
        store(out + start + i + half, b);
    }
}
extern "C" __global__ void co_heads_half(const float *x, const float *weight, Half *out, uint dim, uint heads, uint rows,
                                         float eps, float theta) {
    normalize_heads(x, weight, out, dim, heads, rows, eps, theta);
}
extern "C" __global__ void co_heads_float(const float *x, const float *weight, float *out, uint dim, uint heads, uint rows,
                                          float eps, float theta) {
    normalize_heads(x, weight, out, dim, heads, rows, eps, theta);
}

// Values past the last live element are zero.
extern "C" __global__ void co_half(const float4 *x, Half4 *y, uint live, uint n) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    const float4 a = i < live ? x[i] : make_float4(0.0f, 0.0f, 0.0f, 0.0f);
    y[i] = {{float_to_half(a.x), float_to_half(a.y), float_to_half(a.z), float_to_half(a.w)}};
}

// Every row attends to all rows. The suffix is the head's width.
#define CO_ATTENTION(DIM, T) \
    extern "C" __global__ void co_attention_##DIM(const Half *q, const T *k, const T *v, float *y, uint heads, uint rows) { \
        const uint row = blockIdx.y * (blockDim.x / 32) + threadIdx.x / 32, lane = threadIdx.x % 32; \
        if (row >= rows) return; \
        constexpr uint width = DIM / 32; \
        const u64 at = (u64(row) * heads + blockIdx.x) * DIM + lane * width; \
        const float scale = rsqrtf(float(DIM)); \
        float query[width], acc[width], peak, total; \
        for (uint i = 0; i < width; ++i) query[i] = half_to_float(q[at + i].v); \
        attend(query, k + blockIdx.x * 32, v + blockIdx.x * 32, heads * 32, 0, rows, \
               [&](uint, float x) { return x * scale; }, 1, acc, peak, total); \
        for (uint i = 0; i < width; ++i) y[at + i] = acc[i] / total; \
    }
CO_ATTENTION(96, Halves<3>)
CO_ATTENTION(128, Half4)
CO_ATTENTION(160, Halves<5>)

// Whisper. The three taps of each input channel, zero outside the window.
extern "C" __global__ void whisper_im2col(const float *x, float *patch, uint channels, uint frames, uint stride) {
    const uint c = blockIdx.x * blockDim.x + threadIdx.x, row = blockIdx.y;
    if (c >= channels) return;
    for (uint tap = 0; tap < 3; ++tap) {
        const uint t = row * stride + tap - 1;
        patch[(u64(row) * channels + c) * 3 + tap] = t < frames ? x[u64(t) * channels + c] : 0.0f;
    }
}

// The same as enc_residual, if there is one to add, and then enc_norm.
extern "C" __global__ void wh_norm(float4 *x, const float4 *delta, const float4 *delta_bias, const float4 *weight,
                                   const float4 *bias, float4 *y, uint size, uint residual) {
    const uint width = size / 4;
    float4 *const row = x + u64(blockIdx.x) * width;
    if (residual) {
        delta += u64(blockIdx.x) * width;
        for (uint j = threadIdx.x; j < width; j += blockDim.x) row[j] = add(row[j], add(delta[j], delta_bias[j]));
    }
    layer_norm(x, weight, bias, y, size);
}

// The cache is [head, capacity, 64], so the rows of a head are together. Keys
// have no bias. A source row spans `stride` float4s, of which `width` are its own.
extern "C" __global__ void wh_cache(const float4 *k, const float4 *v, const float4 *bias, Half4 *keys, Half4 *values,
                                    uint n, uint width, uint stride, uint capacity, uint past) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    const uint row = i / width, col = i % width;
    const u64 from = u64(row) * stride + col, to = (u64(col / 16) * capacity + past + row) * 16 + col % 16;
    const float4 a = k[from], b = add(v[from], bias[col]);
    keys[to] = {{float_to_half(a.x), float_to_half(a.y), float_to_half(a.z), float_to_half(a.w)}};
    values[to] = {{float_to_half(b.x), float_to_half(b.y), float_to_half(b.z), float_to_half(b.w)}};
}

// 64-channel heads. A query sees `limit` rows of audio, or the text up to its
// own row if that is zero. Values from the cache already include their bias.
template <typename T>
__device__ __forceinline__ void whisper_attention(const float *q, const float *bias, const T *keys, const T *values, uint stride,
                                                  const float *value_bias, float *out, uint heads, uint limit, uint past) {
    const uint row = blockIdx.y, head = blockIdx.x * 64 + threadIdx.x % 32 * 2;
    const u64 at = u64(row) * heads * 64 + head;
    float query[2], acc[2];
    for (uint i = 0; i < 2; ++i) query[i] = to_half_and_back(q[at + i] + bias[head + i]);
    if (!attend_split(query, keys, values, stride, limit ? limit : past + row + 1,
                      [](uint, float x) { return x * 0.125f; }, acc)) return;
    for (uint i = 0; i < 2; ++i) out[at + i] = value_bias ? acc[i] + value_bias[head + i] : acc[i];
}
extern "C" __global__ void wh_attention_half(const float *q, const float *bias, const Half2 *keys, const Half2 *values,
                                             const float *, float *out, uint heads, uint limit, uint past, uint capacity) {
    const u64 head = u64(blockIdx.x) * capacity * 32;
    whisper_attention(q, bias, keys + head, values + head, 32, nullptr, out, heads, limit, past);
}
// Projections that are not in the cache, with rows of `width` float4s.
extern "C" __global__ void wh_attention_float(const float *q, const float *bias, const Float2 *keys, const Float2 *values,
                                              const float *value_bias, float *out, uint heads, uint limit, uint past, uint width) {
    const uint head = blockIdx.x * 32;
    whisper_attention(q, bias, keys + head, values + head, width * 2, value_bias, out, heads, limit, past);
}

extern "C" __global__ void wh_copy(const float *src, float *dst, uint n) {
    const uint i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) dst[i] = src[i];
}

// Some tokens' largest logit, the first token that has it, and the sum of
// their exponentials relative to it.
struct Mass { float top; uint token; float sum; };
__device__ __forceinline__ Mass no_mass() { return {-INFINITY, ~0u, 0.0f}; }
__device__ __forceinline__ void include(Mass &m, float logit, uint token) {
    if (!isfinite(logit)) return;
    if (logit > m.top) m = {logit, token, m.sum * expf(m.top - logit) + 1.0f};
    else m.sum += expf(logit - m.top);
}
__device__ __forceinline__ Mass warp_mass(Mass m) {
    const float own = m.top;
    warp_first_max(m.top, m.token);
    m.sum = warp_sum(isfinite(own) ? m.sum * expf(own - m.top) : 0.0f);
    return m;
}
// `shared` holds one per warp.
__device__ __forceinline__ Mass block_mass(Mass m, Mass *shared) {
    const uint lane = threadIdx.x % 32;
    m = warp_mass(m);
    __syncthreads();
    if (lane == 0) shared[threadIdx.x / 32] = m;
    __syncthreads();
    return warp_mass(lane < blockDim.x / 32 ? shared[lane] : no_mass());
}

// The probability of one token.
extern "C" __global__ void wh_prob(const float *logits, float *out, uint vocab, uint token) {
    __shared__ Mass shared[32];
    Mass m = no_mass();
    for (uint i = threadIdx.x; i < vocab; i += blockDim.x) include(m, logits[i], i);
    m = block_mass(m, shared);
    if (threadIdx.x) return;
    const float logit = token < vocab ? logits[token] : -INFINITY;
    *out = isfinite(logit) ? expf(logit - m.top) / m.sum : 0.0f;
}

// Greedy choice of the next token, under the timestamp rules in sampling.blood.
// Whether the last two tokens were timestamps, and the latest timestamp.
struct Times { uint last, previous, latest; };
__device__ __forceinline__ Times times_before(const Times *times, uint step, uint timed) {
    return timed && step ? *times : Times{0, 0, 0};
}
// A pair of timestamps, or the one that opens the window, must precede text.
__device__ __forceinline__ bool needs_text(Times t, uint step) { return t.last && (step < 2 || t.previous); }

// First, each of 32 blocks scans its part of the vocabulary for text and for
// timestamps, which begin at `first`. `cap` ends those that can open a window.
extern "C" __global__ void wh_pick_part(const float *logits, const uint *suppress, const Times *times, Mass *part,
                                        uint vocab, uint first, uint eos, uint step, uint timed, uint cap) {
    __shared__ Mass shared[32];
    const Times before = times_before(times, step, timed);
    uint text = 0, text_end = first, time = first, time_end = vocab;
    if (timed && !step) {
        text_end = 0;
        time_end = min(cap, vocab);
    } else if (timed) {
        text_end = first - 1; // Leaves out the token that turns timestamps off.
        if (needs_text(before, step)) {
            time_end = first;
        } else {
            if (before.last) text = eos;
            if (before.latest >= first) time = min(before.last ? before.latest : before.latest + 1, vocab);
        }
    }
    const uint size = (vocab + 31) / 32, start = blockIdx.x * size, end = min(start + size, vocab);
    Mass texts = no_mass(), stamps = no_mass();
    for (uint i = start + threadIdx.x; i < end; i += blockDim.x) {
        const bool is_text = i >= text && i < text_end, is_time = i >= time && i < time_end;
        if ((!is_text && !is_time) || (suppress[i / 32] >> (i % 32) & 1)) continue;
        include(is_text ? texts : stamps, logits[i], i);
    }
    texts = block_mass(texts, shared);
    stamps = block_mass(stamps, shared);
    if (threadIdx.x) return;
    part[blockIdx.x * 2] = texts;
    part[blockIdx.x * 2 + 1] = stamps;
}

// Then one warp merges those parts. The next step reads `next` as its input.
extern "C" __global__ void wh_pick_finish(const Mass *part, Times *times, uint *next, uint4 *out,
                                          uint vocab, uint first, uint, uint step, uint timed, uint) {
    const uint lane = threadIdx.x;
    const Times before = times_before(times, step, timed);
    const Mass text = warp_mass(part[lane * 2]), stamp = warp_mass(part[lane * 2 + 1]);
    if (lane) return;
    // Timestamps win if they are likelier together than any single text token.
    const bool must_time = timed && step && !needs_text(before, step) && isfinite(stamp.top) &&
                           stamp.top + logf(stamp.sum) > text.top;
    const bool is_text = !must_time && text.top >= stamp.top;
    const Mass best = is_text ? text : stamp, other = is_text ? stamp : text;
    const bool valid = isfinite(best.top) && best.token < vocab;
    float total = best.sum;
    if (!must_time && isfinite(other.top)) total += other.sum * expf(other.top - best.top);
    // Rounded like the scores of sampled tokens.
    const float logprob = valid ? best.top - (best.top + logf(total)) : 0.0f;
    const uint token = valid ? best.token : 0;
    *next = token;
    *out = make_uint4(token, __float_as_uint(logprob), valid, 0);
    if (timed) {
        const bool is_time = valid && token >= first;
        *times = {is_time, before.last, is_time ? token : before.latest};
    }
}
