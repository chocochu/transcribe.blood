#include <metal_stdlib>
using namespace metal;

inline float co_silu(float x) { return x / (1.0f + exp(-x)); }

// pk_spatial and pk_flatten with SiLU in place of ReLU.
kernel void co_spatial(const device float *x, const device float *previous_bias,
                       const device float *w, const device float *bias, device float *y,
                       constant uint *p, uint3 i [[thread_position_in_grid]]) {
    const uint channels = p[0], bins = p[1], frames = p[2];
    if (i.x >= channels) return;
    float sum = 0;
    for (uint j = 0; j < 9; ++j) {
        const uint t = 2 * i.z + j / 3 - 1, f = 2 * i.y + j % 3 - 1;
        if (t < frames && f < bins)
            sum = fma(co_silu(x[(t * bins + f) * channels + i.x] + previous_bias[i.x]), w[9 * i.x + j], sum);
    }
    y[(i.z * (bins / 2) + i.y) * channels + i.x] = sum + bias[i.x];
}

kernel void co_flatten(const device float *x, const device float *bias, device float *flat,
                       constant uint *p, uint3 i [[thread_position_in_grid]]) {
    const uint channels = p[0], bins = p[1], skip = p[2];
    if (i.x >= channels) return;
    const uint pixel = (i.z + skip) * bins + i.y;
    flat[(i.z * channels + i.x) * bins + i.y] = co_silu(x[pixel * channels + i.x] + bias[i.x]);
}

kernel void co_swiglu(device float *gate, const device float *up, const device float *gate_bias,
                      const device float *up_bias, constant uint *p, uint i [[thread_position_in_grid]]) {
    if (i >= p[0]) return;
    const uint col = i % p[1];
    gate[i] = co_silu(gate[i] + gate_bias[col]) * (up[i] + up_bias[col]);
}

// One SIMD group per head and row, for any head width divisible by 32. RMS
// normalization, then rotation of the first half of the head against the
// second. A zero base leaves the positions out. Rows past the end are zero.
template <typename T>
kernel void co_heads(const device float *x, const device float *weight, device T *out, constant uint *p,
                     uint2 group [[threadgroup_position_in_grid]], uint lane [[thread_index_in_simdgroup]]) {
    const uint dim = p[0], heads = p[1], rows = p[2], half_dim = dim / 2;
    const uint start = (group.y * heads + group.x) * dim;
    const bool live = group.y < rows;
    float sum = 0;
    for (uint i = lane; i < dim && live; i += 32) sum += x[start + i] * x[start + i];
    const float scale = 1.0f / sqrt(simd_sum(sum) / float(dim) + as_type<float>(p[3]));
    const float base = as_type<float>(p[4]);
    for (uint i = lane; i < half_dim; i += 32) {
        if (!live) {
            out[start + i] = out[start + i + half_dim] = 0;
            continue;
        }
        const float a = x[start + i] * scale * weight[i];
        const float b = x[start + i + half_dim] * scale * weight[i + half_dim];
        const float angle = base > 0 ? float(group.y) * pow(base, float(2 * i) * (-1.0f / float(dim))) : 0;
        const float c = cos(angle), s = sin(angle);
        out[start + i] = T(a * c - b * s);
        out[start + i + half_dim] = T(b * c + a * s);
    }
}
template [[host_name("co_heads_half")]] kernel void co_heads<half>(
    const device float *, const device float *, device half *, constant uint *, uint2, uint);
template [[host_name("co_heads_float")]] kernel void co_heads<float>(
    const device float *, const device float *, device float *, constant uint *, uint2, uint);

// Values past the last live element are zero.
kernel void co_half(const device float4 *x, device half4 *y, constant uint *p, uint i [[thread_position_in_grid]]) {
    if (i < p[1]) y[i] = i < p[0] ? half4(x[i]) : half4(0);
}

// Eight queries of one head attend to every row, 64 keys at a time with a
// running softmax. The packed inputs are padded with zeros to eight rows.
kernel void co_attention(const device half *q, const device half *k, const device half *v,
                         device float *out, constant uint *p, uint2 group [[threadgroup_position_in_grid]],
                         uint sg [[simdgroup_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]]) {
    const uint dim = p[0], heads = p[1], rows = p[2], stride = dim * heads;
    const uint head = group.x * dim, first = group.y * 8;
    const float scale = 1.0f / sqrt(float(dim));
    threadgroup float scores[8 * 64];
    threadgroup float output[8 * 160];
    float peak[2] = {-FLT_MAX, -FLT_MAX}, sum[2] = {};
    for (uint j = 0; j < 2; ++j)
        for (uint d = lane; d < dim; d += 32) output[(sg + 4 * j) * dim + d] = 0;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    for (uint start = 0; start < rows; start += 64) {
        const uint n = min(64u, rows - start);
        for (uint col = sg * 8; col < n; col += 32) {
            simdgroup_float8x8 acc = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);
            for (uint d = 0; d < dim; d += 8) {
                simdgroup_half8x8 a, b;
                simdgroup_load(a, q + first * stride + head + d, stride);
                simdgroup_load(b, k + (start + col) * stride + head + d, stride, ulong2(0), true);
                simdgroup_multiply_accumulate(acc, a, b, acc);
            }
            simdgroup_store(acc, scores + col, 64);
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        for (uint j = 0; j < 2; ++j) {
            const uint r = sg + 4 * j, i = r * 64 + 2 * lane;
            float2 s;
            s.x = 2 * lane < n ? scores[i] * scale : -FLT_MAX;
            s.y = 2 * lane + 1 < n ? scores[i + 1] * scale : -FLT_MAX;
            const float m = simd_max(max(peak[j], max(s.x, s.y)));
            const float f = exp(peak[j] - m);
            const float2 w = exp(s - m);
            peak[j] = m;
            sum[j] = sum[j] * f + simd_sum(w.x + w.y);
            scores[i] = w.x;
            scores[i + 1] = w.y;
            for (uint d = lane; d < dim; d += 32) output[r * dim + d] *= f;
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        for (uint d = sg * 8; d < dim; d += 32) {
            simdgroup_float8x8 acc;
            simdgroup_load(acc, output + d, dim);
            for (uint col = 0; col < n; col += 8) {
                simdgroup_float8x8 a;
                simdgroup_half8x8 b;
                simdgroup_load(a, scores + col, 64);
                simdgroup_load(b, v + (start + col) * stride + head + d, stride);
                simdgroup_multiply_accumulate(acc, a, b, acc);
            }
            simdgroup_store(acc, output + d, dim);
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
    }
    for (uint j = 0; j < 2; ++j) {
        const uint r = sg + 4 * j, row = first + r;
        for (uint d = lane; d < dim && row < rows; d += 32)
            out[row * stride + head + d] = output[r * dim + d] * (1.0f / sum[j]);
    }
}
