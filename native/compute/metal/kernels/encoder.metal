#include <metal_stdlib>
using namespace metal;

// Abramowitz & Stegun 7.1.26, as used for erf GELU by the reference Metal path.
inline float enc_gelu(float x) {
    const float scaled = 0.7071067811865475f * x;
    const float z = fabs(scaled);
    const float t = 1.0f / (1.0f + 0.3275911f * z);
    const float poly = ((((1.061405429f * t - 1.453152027f) * t + 1.421413741f)
                         * t - 0.284496736f) * t + 0.254829592f) * t;
    return 0.5f * x * (1.0f + sign(scaled) * (1.0f - poly * exp(-z * z)));
}

// Each chunk is an independent [frequency, time] image. Read the unpadded
// mel directly, supplying zero for both spatial padding and the short tail.
kernel void enc_conv0(const device float *mel, const device float *w,
                      const device float *bias, device float *y, constant uint *p,
                      uint3 i [[thread_position_in_grid]]) {
    const uint channels = p[0], width = p[1], bins = p[2], frames = p[3], first = p[4];
    if (i.x >= channels) return;
    const uint height = (bins + 1) / 2;
    const uint chunk = first + i.z / height;
    float sum = 0;
    for (uint j = 0; j < 9; ++j) {
        const uint f = 2 * (i.z % height) + j / 3 - 1;
        const uint t = 2 * i.y + j % 3 - 1;
        const uint frame = chunk * width + t;
        if (f < bins && t < width && frame < frames) {
            // im2col stores the sampled values in binary16 before the dot product.
            sum = fma(float(half(mel[f * frames + frame])), w[i.x * 9 + j], sum);
        }
    }
    y[(i.z * ((width + 1) / 2) + i.y) * channels + i.x] = enc_gelu(sum + bias[i.x]);
}

// Activations are [chunk, frequency, time, channel]. Pack non-overlapping
// output rows in the GGUF kernel's [channel, kernel_y, kernel_x] order.
kernel void enc_im2col(const device float *x, device float *patch, constant uint *p,
                       uint3 i [[thread_position_in_grid]]) {
    const uint channels = p[0], width = p[1], height = p[2];
    if (i.x >= channels) return;
    const uint rows = (height + 1) / 2, chunk = i.z / rows;
    const uint out = (i.z * ((width + 1) / 2) + i.y) * channels + i.x;
    for (uint j = 0; j < 9; ++j) {
        const uint f = 2 * (i.z % rows) + j / 3 - 1;
        const uint t = 2 * i.y + j % 3 - 1;
        patch[out * 9 + j] = f < height && t < width
            ? x[((chunk * height + f) * width + t) * channels + i.x] : 0;
    }
}

// The input column to conv_out is channel * downsampled_bins + frequency.
kernel void enc_flatten(const device float *x, const device float *bias,
                        device float *flat, constant uint *p,
                        uint3 i [[thread_position_in_grid]]) {
    const uint channels = p[0], width = p[1], height = p[2];
    if (i.x >= channels) return;
    const uint src = (i.z * width + i.y) * channels + i.x;
    const uint row = (i.z / height) * width + i.y;
    flat[(row * channels + i.x) * height + i.z % height] = enc_gelu(x[src] + bias[i.x]);
}

kernel void enc_bias(device float *x, const device float *bias, constant uint *p,
                     uint i [[thread_position_in_grid]]) {
    if (i >= p[0]) return;
    const float v = x[i] + bias[i % p[1]];
    x[i] = p[2] ? enc_gelu(v) : v;
}

kernel void enc_residual(device float *x, const device float *delta, const device float *bias,
                         constant uint *p, uint i [[thread_position_in_grid]]) {
    if (i < p[0]) x[i] += delta[i] + bias[i % p[1]];
}

inline float enc_sum(float v, threadgroup float *partial, uint tid, uint lane) {
    const float sum = simd_sum(v);
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (lane == 0) partial[tid / 32] = sum;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    return simd_sum(lane < 8 ? partial[lane] : 0.0f);
}

// One group of 256 threads per row, with a second pass for centered variance.
kernel void enc_norm(const device float4 *x, const device float4 *weight,
                     const device float4 *bias, device float4 *y, constant uint *p,
                     uint row [[threadgroup_position_in_grid]],
                     uint tid [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]]) {
    threadgroup float partial[8];
    const uint width = p[0] / 4, start = row * width;
    float4 sum = 0;
    for (uint j = tid; j < width; j += 256) sum += x[start + j];
    const float mean = enc_sum(dot(sum, float4(1)), partial, tid, lane) / float(p[0]);
    float squares = 0;
    for (uint j = tid; j < width; j += 256) {
        const float4 centered = x[start + j] - mean;
        squares += dot(centered, centered);
    }
    const float variance = enc_sum(squares, partial, tid, lane) / float(p[0]);
    const float scale = rsqrt(variance + 1e-5f);
    for (uint j = tid; j < width; j += 256)
        y[start + j] = ((x[start + j] - mean) * scale) * weight[j] + bias[j];
}

// For both attention kernels, Q rounds to half, K and V stay in float, and
// the 64-channel heads use a score scale of 1/sqrt(64).
//
// Short sequences fit into one SIMD group's softmax. Two sets of sixteen
// lanes reduce alternating key rows, each lane covering four head channels.
kernel void enc_short(const device float4 *q, const device float4 *k, const device float4 *v,
                      device float4 *y, constant uint *p, uint2 group [[threadgroup_position_in_grid]],
                      uint lane [[thread_index_in_simdgroup]]) {
    const uint rows = p[0], stride = p[1] / 4, parity = lane / 16;
    const uint col = group.x * 16 + lane % 16, query = group.y * stride + col;
    const float4 a = float4(half4(q[query]));
    float score = -FLT_MAX;
    for (uint i = 0; i < rows; i += 2) {
        const uint key = i + parity;
        float s = key < rows ? dot(k[key * stride + col], a) : 0;
        for (uint d = 8; d; d >>= 1) s += simd_shuffle_down(s, d);
        // Lanes 0 and 16 hold the two dot products. Assign one key to each
        // lane for the subsequent softmax across the whole SIMD group.
        s = simd_shuffle(s, ushort((lane & 1) * 16));
        if ((lane / 2) * 2 == i && lane < rows) score = s * 0.125f;
    }
    const float weight = exp(score - simd_max(score));
    const float inv_sum = 1.0f / simd_sum(weight);
    float4 accum = 0;
    for (uint i = 0; i < rows; i += 2) {
        const uint key = i + parity;
        const float w = simd_shuffle(weight, ushort(key));
        if (key < rows) accum += v[key * stride + col] * w;
    }
    accum += simd_shuffle_down(accum, 16);
    if (lane < 16) y[query] = accum * inv_sum;
}

// Eight queries attend over all valid rows of one head. Stream 64 keys at a
// time with online softmax. Only the last partial matrix tile needs padding.
kernel void enc_attention(const device float2 *q, const device float *k, const device float *v,
                          device float2 *y, constant uint *p, uint2 group [[threadgroup_position_in_grid]],
                          uint sg [[simdgroup_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]]) {
    const uint rows = p[0], stride = p[1], head = group.x * 64;
    const uint row = group.y * 8 + sg, tid = sg * 32 + lane;
    const uint pos = (row * stride + head) / 2 + lane;
    const uint rem = rows % 8, last = ((rows - rem + sg) * stride + head) / 2 + lane;
    threadgroup half2 query[8 * 32];
    threadgroup float2 output[8 * 32], tail[8 * 32];
    threadgroup float scores[8 * 64];
    query[tid] = row < rows ? half2(q[pos]) : half2(0);
    output[tid] = 0;
    if (rem) tail[tid] = sg < rem ? ((const device float2 *)k)[last] : float2(0);
    threadgroup_barrier(mem_flags::mem_threadgroup);

    float peak = -FLT_MAX, total = 0;
    for (uint start = 0; start < rows; start += 64) {
        const uint n = min(64u, rows - start), base = start * stride + head;
        const uint col = sg * 8;
        if (col < n) {
            simdgroup_float8x8 dot = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);
            for (uint d = 0; d < 64; d += 8) {
                simdgroup_half8x8 a;
                simdgroup_float8x8 b;
                simdgroup_load(a, (threadgroup half *)query + d, 64);
                if (col + 8 <= n) simdgroup_load(b, k + base + col * stride + d, stride, ulong2(0), true);
                else simdgroup_load(b, (threadgroup float *)tail + d, 64, ulong2(0), true);
                simdgroup_multiply_accumulate(dot, a, b, dot);
            }
            simdgroup_store(dot, scores + col, 64);
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        float2 s;
        s.x = 2 * lane < n ? scores[tid * 2] * 0.125f : -FLT_MAX;
        s.y = 2 * lane + 1 < n ? scores[tid * 2 + 1] * 0.125f : -FLT_MAX;
        const float next = simd_max(max(peak, max(s.x, s.y)));
        const float old = exp(peak - next);
        const float2 w = exp(s - next);
        peak = next;
        total = total * old + simd_sum(w.x + w.y);
        scores[tid * 2] = w.x;
        scores[tid * 2 + 1] = w.y;
        output[tid] *= old;
        if (n % 8) tail[tid] = sg < rem ? ((const device float2 *)v)[last] : float2(0);
        threadgroup_barrier(mem_flags::mem_threadgroup);
        simdgroup_float8x8 acc;
        simdgroup_load(acc, (threadgroup float *)output + col, 64);
        for (uint j = 0; j < n; j += 8) {
            simdgroup_float8x8 a, b;
            simdgroup_load(a, scores + j, 64);
            if (j + 8 <= n) simdgroup_load(b, v + base + j * stride + col, stride);
            else simdgroup_load(b, (threadgroup float *)tail + col, 64);
            simdgroup_multiply_accumulate(acc, a, b, acc);
        }
        simdgroup_store(acc, (threadgroup float *)output + col, 64);
        threadgroup_barrier(mem_flags::mem_threadgroup);
    }
    if (row < rows) y[pos] = output[tid] * (1.0f / total);
}

// Each SIMD group holds two blocks of eight queries and their outputs in
// registers. Two 8x8 products per query block cover the next 16 keys.
// Four lanes own a row on Apple GPUs, paired by lane bits 0 and 3.
inline float2 enc_pair(simdgroup_float8x8 m) {
    return float2(m.thread_elements()[0], m.thread_elements()[1]);
}

inline simdgroup_float8x8 enc_fragment(float2 pair) {
    simdgroup_float8x8 m;
    m.thread_elements()[0] = pair.x;
    m.thread_elements()[1] = pair.y;
    return m;
}

#define ENC_UNROLL _Pragma("clang loop unroll(full)")
kernel void enc_attention_16(const device float *q, const device float *k, const device float *v,
                             device float *out, constant uint *p, uint2 group [[threadgroup_position_in_grid]]) {
    const uint rows = p[0], stride = p[1], head = group.x * 64;
    const uint base = group.y * 16 * stride + head;
    simdgroup_half8x8 query[2][8];
    simdgroup_float8x8 acc[2][8];
    float peak[2] = {-FLT_MAX, -FLT_MAX}, total[2] = {0, 0};
    ENC_UNROLL for (uint a = 0; a < 2; ++a) {
        ENC_UNROLL for (uint d = 0; d < 8; ++d) {
            simdgroup_float8x8 src;
            simdgroup_load(src, q + base + a * 8 * stride + d * 8, stride);
            query[a][d].thread_elements()[0] = half(src.thread_elements()[0]);
            query[a][d].thread_elements()[1] = half(src.thread_elements()[1]);
            acc[a][d] = make_filled_simdgroup_matrix<float, 8, 8>(0);
        }
    }
    for (uint key = 0; key < rows; key += 16) {
        simdgroup_float8x8 scores[2][2];
        ENC_UNROLL for (uint b = 0; b < 2; ++b) {
            ENC_UNROLL for (uint a = 0; a < 2; ++a)
                scores[a][b] = make_filled_simdgroup_matrix<float, 8, 8>(0);
            ENC_UNROLL for (uint d = 0; d < 8; ++d) {
                simdgroup_float8x8 kt;
                simdgroup_load(kt, k + (key + 8*b) * stride + head + d*8, stride, ulong2(0), true);
                ENC_UNROLL for (uint a = 0; a < 2; ++a)
                    simdgroup_multiply_accumulate(scores[a][b], query[a][d], kt, scores[a][b]);
            }
        }
        ENC_UNROLL for (uint a = 0; a < 2; ++a) {
            const float2 x = enc_pair(scores[a][0]) * 0.125f, y = enc_pair(scores[a][1]) * 0.125f;
            float next = max(peak[a], max(max(x.x, x.y), max(y.x, y.y)));
            next = max(next, simd_shuffle_xor(next, 1));
            next = max(next, simd_shuffle_xor(next, 8));
            const float old = exp(peak[a] - next);
            const float2 u = exp(x - next), w = exp(y - next);
            float sum = (u.x + u.y) + (w.x + w.y);
            sum += simd_shuffle_xor(sum, 1);
            sum += simd_shuffle_xor(sum, 8);
            peak[a] = next;
            total[a] = total[a] * old + sum;
            scores[a][0] = enc_fragment(u);
            scores[a][1] = enc_fragment(w);
            ENC_UNROLL for (uint d = 0; d < 8; ++d)
                acc[a][d] = enc_fragment(enc_pair(acc[a][d]) * old);
        }
        ENC_UNROLL for (uint b = 0; b < 2; ++b) {
            ENC_UNROLL for (uint d = 0; d < 8; ++d) {
                simdgroup_float8x8 value;
                simdgroup_load(value, v + (key + 8*b) * stride + head + d*8, stride);
                ENC_UNROLL for (uint a = 0; a < 2; ++a)
                    simdgroup_multiply_accumulate(acc[a][d], scores[a][b], value, acc[a][d]);
            }
        }
    }
    ENC_UNROLL for (uint a = 0; a < 2; ++a) {
        const float inv = 1.0f / total[a];
        ENC_UNROLL for (uint d = 0; d < 8; ++d)
            simdgroup_store(enc_fragment(enc_pair(acc[a][d]) * inv), out + base + a*8*stride + d*8, stride);
    }
}
#undef ENC_UNROLL
