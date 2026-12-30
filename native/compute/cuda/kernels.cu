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

// One segment of K for one column and up to Rows rows.
template <typename W, uint Rows>
__device__ __forceinline__ void accumulate(const W *w, const float *x, uint k, uint m, uint row, bool active,
                                           uint col, uint segment, float *acc) {
    const uint blocks = (k + 31) / 32;
    for (uint r = 0; r < Rows; ++r) acc[r] = 0.0f;
    if (!active) return;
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

// Up to eight rows: one thread per column and segment, reading weights once.
template <typename W, uint Rows>
__device__ __forceinline__ void mm_short(const W *w, const float *x, float *y, uint k, uint n, uint m, uint segments) {
    __shared__ float sums[1024];
    const uint cols = blockDim.x / segments;
    const uint c = threadIdx.x % cols, segment = threadIdx.x / cols;
    const uint col = blockIdx.x * cols + c, row = blockIdx.y * Rows;
    float acc[Rows];
    accumulate<W, Rows>(w, x, k, m, row, col < n, col, segment, acc);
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

// Every lane gets the same total, added in the same order for every warp.
__device__ __forceinline__ float warp_sum(float v) {
#pragma unroll
    for (uint d = 16; d; d >>= 1) v += __shfl_xor_sync(~0u, v, d);
    return v;
}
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
extern "C" __global__ void enc_norm(const float4 *x, const float4 *weight, const float4 *bias, float4 *y, uint size) {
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

// Attention. A warp owns one query of one head and streams 32 keys at a time
// with online softmax, so a row does not depend on the others in its batch.
// Keys and values of a head span 256 bytes: 64 floats or 128 halves.
struct alignas(8) Half4 { unsigned short v[4]; };
struct alignas(8) Float2 { float v[2]; };
__device__ __forceinline__ void unpack(const Half4 *p, float *out) {
    const Half4 a = *p;
    for (uint i = 0; i < 4; ++i) out[i] = half_to_float(a.v[i]);
}
__device__ __forceinline__ void unpack(const Float2 *p, float *out) {
    const Float2 a = *p;
    for (uint i = 0; i < 2; ++i) out[i] = a.v[i];
}

// Add all lanes of 32 values at once, halving the values each lane holds at
// every step. Lane t ends up with the total of value t in p[0].
// Recursion instead of loops keeps the array in registers on older cards.
template <uint Half, uint T = 0>
__device__ __forceinline__ void fold(float *p, uint lane) {
    const bool upper = lane & Half;
    const float low = p[T], high = p[T + Half];
    p[T] = (upper ? high : low) + __shfl_xor_sync(~0u, upper ? low : high, Half);
    if constexpr (T + 1 < Half) fold<Half, T + 1>(p, lane);
    else if constexpr (Half > 1) fold<Half / 2>(p, lane);
}

// All pointers start at the head. `stride` counts elements of T per row.
template <typename T, uint Width>
__device__ __forceinline__ void attend(const float *q, const T *keys, const T *values, float *out,
                                       uint stride, uint end, float scale) {
    const uint lane = threadIdx.x % 32;
    float query[Width], acc[Width], peak = -FLT_MAX, total = 0.0f;
    for (uint i = 0; i < Width; ++i) { query[i] = q[lane * Width + i]; acc[i] = 0.0f; }
    for (uint start = 0; start < end; start += 32) {
        const uint n = min(32u, end - start);
        float p[32], v[Width];
#pragma unroll
        for (uint t = 0; t < 32; ++t) {
            p[t] = 0.0f;
            if (t < n) {
                unpack(keys + u64(start + t) * stride + lane, v);
                for (uint i = 0; i < Width; ++i) p[t] = fmaf(v[i], query[i], p[t]);
            }
        }
        fold<16>(p, lane);
        const float score = lane < n ? p[0] * scale : -FLT_MAX;
        const float top = warp_max(fmaxf(peak, score));
        const float factor = expf(peak - top), w = lane < n ? expf(score - top) : 0.0f;
        for (uint i = 0; i < Width; ++i) acc[i] *= factor;
#pragma unroll
        for (uint t = 0; t < 32; ++t) {
            const float share = __shfl_sync(~0u, w, t);
            if (t < n) {
                unpack(values + u64(start + t) * stride + lane, v);
                for (uint i = 0; i < Width; ++i) acc[i] = fmaf(v[i], share, acc[i]);
            }
        }
        total = fmaf(total, factor, warp_sum(w));
        peak = top;
    }
    const float inverse = 1.0f / total;
    for (uint i = 0; i < Width; ++i) out[lane * Width + i] = acc[i] * inverse;
}

// 64-channel heads. Every row attends to all rows.
extern "C" __global__ void enc_attention(const float *q, const Float2 *k, const Float2 *v, float *y, uint rows, uint d) {
    const uint row = blockIdx.y * (blockDim.x / 32) + threadIdx.x / 32;
    if (row >= rows) return;
    const u64 at = u64(row) * d + blockIdx.x * 64;
    attend<Float2, 2>(q + at, k + blockIdx.x * 32, v + blockIdx.x * 32, y + at, d / 2, rows, 0.125f);
}

// 128-channel heads over a cache of halves. Row r attends to 0..past + r.
extern "C" __global__ void dec_attention(const float *q, const Half4 *keys, const Half4 *values, float *out,
                                         uint heads, uint kv_heads, uint rows, uint past) {
    const uint row = blockIdx.y * (blockDim.x / 32) + threadIdx.x / 32, head = blockIdx.x;
    if (row >= rows) return;
    const u64 at = (u64(row) * heads + head) * 128;
    const uint kv = head / (heads / kv_heads) * 32;
    attend<Half4, 4>(q + at, keys + kv, values + kv, out + at, kv_heads * 32, past + row + 1, 0.08838834764831845f);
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

// Both one-row projections and SwiGLU, with the additions of mm_short.
extern "C" __global__ void dec_gate_pair(const Q8 *gate, const Q8 *up, const float *x, float *out,
                                         uint k, uint n, uint segments) {
    __shared__ float sums[2][1024];
    const uint cols = blockDim.x / segments;
    const uint c = threadIdx.x % cols, segment = threadIdx.x / cols, col = blockIdx.x * cols + c;
    float g, u;
    accumulate<Q8, 1>(gate, x, k, 1, 0, col < n, col, segment, &g);
    accumulate<Q8, 1>(up, x, k, 1, 0, col < n, col, segment, &u);
    sums[0][threadIdx.x] = g;
    sums[1][threadIdx.x] = u;
    __syncthreads();
    if (segment != 0 || col >= n) return;
    for (uint s = 1; s < segments; ++s) { g += sums[0][s * cols + c]; u += sums[1][s * cols + c]; }
    out[col] = swiglu(g, u);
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
