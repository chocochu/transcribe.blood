#include <metal_stdlib>
using namespace metal;

// Unified FastConformer. Numerical conventions follow the MIT-licensed
// transcribe.cpp Conformer graph and ggml Metal convolution/attention paths.
// Spatial tensors use [time, frequency, channel] until the final transpose.
kernel void pk_patch(const device float *mel, device float *patch, constant uint *p,
                     uint2 i [[thread_position_in_grid]]) {
    const uint bins = p[0], frames = p[1], stride = p[2], start = p[3];
    if (i.x >= bins / 2) return;
    const uint pixel = i.y * (bins / 2) + i.x;
    for (uint j = 0; j < 9; ++j) {
        const uint t = 2 * i.y + j / 3 - 1, f = 2 * i.x + j % 3 - 1;
        patch[pixel * 9 + j] = t < frames && f < bins ? mel[f * stride + start + t] : 0;
    }
}

// Fold the preceding ReLU into the load. Each depthwise patch stays
// in float, unlike the surrounding matrix products. Rows from frames up to
// extent are zero before the preceding bias.
kernel void pk_spatial(const device float *x, const device float *previous_bias,
                       const device float *w, const device float *bias, device float *y,
                       constant uint *p, uint3 i [[thread_position_in_grid]]) {
    const uint channels = p[0], bins = p[1], frames = p[2], extent = p[3];
    if (i.x >= channels) return;
    float sum = 0;
    for (uint j = 0; j < 9; ++j) {
        const uint t = 2 * i.z + j / 3 - 1, f = 2 * i.y + j % 3 - 1;
        if (t < extent && f < bins) {
            const float a = (t < frames ? x[(t * bins + f) * channels + i.x] : 0) + previous_bias[i.x];
            sum = fma(fmax(0.0f, a), w[9 * i.x + j], sum);
        }
    }
    y[(i.z * (bins / 2) + i.y) * channels + i.x] = sum + bias[i.x];
}

kernel void pk_flatten(const device float *x, const device float *bias, device float *flat,
                       constant uint *p, uint3 i [[thread_position_in_grid]]) {
    const uint channels = p[0], bins = p[1], skip = p[2];
    if (i.x >= channels) return;
    const uint pixel = (i.z + skip) * bins + i.y;
    flat[(i.z * channels + i.x) * bins + i.y] = fmax(0.0f, x[pixel * channels + i.x] + bias[i.x]);
}

kernel void pk_scale(device float *x, constant uint *p, uint i [[thread_position_in_grid]]) {
    if (i < p[0]) x[i] *= as_type<float>(p[1]);
}

kernel void pk_silu(device float *x, const device float *bias, constant uint *p,
                    uint i [[thread_position_in_grid]]) {
    if (i >= p[0]) return;
    const float a = x[i] + bias[i % p[1]];
    x[i] = a / (1.0f + exp(-a));
}

kernel void pk_residual(device float *x, const device float *delta, const device float *bias,
                        constant uint *p, uint i [[thread_position_in_grid]]) {
    if (i < p[0]) x[i] += (delta[i] + bias[i % p[1]]) * as_type<float>(p[2]);
}

// The temporal padding mask belongs after GLU. Overhang rows are still
// computed in the depthwise convolution and in the rest of the block.
kernel void pk_glu(const device float *x, const device float *bias, device float *y,
                   constant uint *p, uint2 i [[thread_position_in_grid]]) {
    const uint d = p[0], col = i.x, row = i.y;
    if (col >= d) return;
    const uint a = (2 * row) * d + col;
    const float gate = x[a] + bias[col], value = x[a + d] + bias[col + d];
    y[row * d + col] = row < p[1] ? gate * (1.0f / (1.0f + exp(-value))) : 0;
}

kernel void pk_temporal(const device float *x, const device float *w, const device float *bias,
                        const device float *scale, device float *y, constant uint *p,
                        uint2 i [[thread_position_in_grid]]) {
    const uint d = p[0], rows = p[1], taps = p[2];
    if (i.x >= d) return;
    float sum = 0;
    for (uint j = 0; j < taps; ++j) {
        const uint t = i.y + j - taps / 2;
        if (t < rows) sum = fma(x[t * d + i.x], w[i.x * taps + j], sum);
    }
    // Preserve the float rounding between the two batch-norm operations.
    y[i.y * d + i.x] = (sum + bias[i.x]) * scale[i.x];
}

// Split Q + u (content) and Q + v (position) before rounding. The latter
// stays float in head-major order for its independent matrix product.
kernel void pk_qkv(const device float4 *raw, const device float4 *qb,
                   const device float4 *kb, const device float4 *vb,
                   const device float4 *u, const device float4 *v,
                   device float4 *qkv, device float4 *relative, constant uint *p,
                   uint2 i [[thread_position_in_grid]]) {
    const uint rows = p[0], stride = p[1] / 4, padded = p[2], kind = p[3];
    const uint pos = i.y * stride + i.x, plane = rows * stride, size = padded * stride;
    if (i.y >= rows) {
        qkv[pos] = qkv[size + pos] = qkv[2 * size + pos] = 0;
        return;
    }
    const float4 q = raw[pos] + qb[i.x];
    const float4 key = raw[plane + pos] + kb[i.x];
    const float4 value = raw[2 * plane + pos] + vb[i.x];
    relative[((i.x / 32) * rows + i.y) * 32 + i.x % 32] = q + v[i.x];
    qkv[pos] = float4(half4(q + u[i.x]));
    // The stock Q8_0 checkpoint uses half K/V. Full-float projection
    // weights instead keep K/V in float, following the automatic KV policy.
    qkv[size + pos] = kind ? float4(half4(key)) : key;
    qkv[2 * size + pos] = kind ? float4(half4(value)) : value;
}

kernel void pk_positions(const device float4 *x, device float4 *y, constant uint *p,
                         uint2 i [[threadgroup_position_in_grid]],
                         uint2 groups [[threadgroups_per_grid]], uint lane [[thread_index_in_simdgroup]]) {
    y[(i.x * p[0] + i.y) * 32 + lane] = x[(i.y * groups.x + i.x) * 32 + lane];
}

// Above 16 rows mm_f32 rounds both operands to half before accumulating
// in groups of eight. Read positions in projection order and batch heads
// along Z. Skip tiles outside the visible range, including local TDT attention.
kernel void pk_relative(const device float *pos, const device float *query,
                        device float *scores, constant uint *p,
                        uint3 group [[threadgroup_position_in_grid]], uint lane [[thread_index_in_simdgroup]]) {
    const uint rows = p[0], d = p[1], head = p[2] + group.z, count = p[3];
    const uint first = group.y * 16, offset = group.x * 16, radius = count / 2;
    if (first + offset >= rows + radius || first + offset + 30 < radius) return;

    // Slide a partial tile inward for full, in-bounds matrix loads.
    const uint row = min(first, rows - 16), col = min(offset, count - 16);
    const device float *q = query + (head * rows + row) * 128;
    const device float *r = pos + col * d + head * 128;
    simdgroup_float8x8 acc[2][2];
    for (uint a = 0; a < 2; ++a)
        for (uint b = 0; b < 2; ++b)
            acc[a][b] = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);
    for (uint k = 0; k < 128; k += 8) {
        simdgroup_half8x8 x[2], w[2];
        for (uint i = 0; i < 2; ++i) {
            simdgroup_float8x8 qa, rb;
            simdgroup_load(qa, q + i * 8 * 128 + k, 128);
            simdgroup_load(rb, r + i * 8 * d + k, d, ulong2(0), true);
            for (uint j = 0; j < 2; ++j) {
                x[i].thread_elements()[j] = half(qa.thread_elements()[j]);
                w[i].thread_elements()[j] = half(rb.thread_elements()[j]);
            }
        }
        for (uint a = 0; a < 2; ++a)
            for (uint b = 0; b < 2; ++b)
                simdgroup_multiply_accumulate(acc[a][b], x[a], w[b], acc[a][b]);
    }
    device float *out = scores + (group.z * rows + row) * count + col;
    threadgroup float tail[16 * 16];
    const bool full = row == first && col == offset;
    for (uint a = 0; a < 2; ++a) {
        for (uint b = 0; b < 2; ++b) {
            if (full) simdgroup_store(acc[a][b], out + 8 * a * count + 8 * b, count);
            else simdgroup_store(acc[a][b], tail + 8 * a * 16 + 8 * b, 16);
        }
    }
    if (full) return;
    simdgroup_barrier(mem_flags::mem_threadgroup);
    // Only write this tile's suffix, never the preceding tile's cells.
    for (uint i = lane; i < 16 * 16; i += 32)
        if (row + i / 16 >= first && col + i % 16 >= offset)
            out[(i / 16) * count + i % 16] = tail[i];
}

// Relative shift and chunk mask. Each query in a chunk sees the same
// interval of keys. Both axes exclude subsampling overhang.
inline float pk_score(const device float *rel, constant uint *p,
                      uint head, uint query, uint key, float content) {
    const uint rows = p[0], valid = p[3], left = p[4], chunk = p[5], right = p[6];
    const uint radius = p[7];
    if (query >= valid || key >= valid || key + radius < query || key > query + radius) return -FLT_MAX;
    if (chunk) {
        const uint start = (query / chunk) * chunk;
        if (key + left < start || key >= start + chunk + right) return -FLT_MAX;
    }
    const uint index = (head * rows + query) * (2 * radius + 1) + (radius + key - query);
    constexpr float scale = 0.08838834764831845f; // 1 / sqrt(128)
    const float mask = float(half(rel[index] * scale));
    // The tiled kernel rounds QK's scale before adding the half mask.
    // Its vector counterpart fuses the multiply and add.
    return rows < 20 ? fma(content, scale, mask) : fma(content, scale, 0.0f) + mask;
}

// Fewer than 20 queries use one SIMD group per head and row. Every
// lane covers four adjacent channels and holds one key's softmax weight.
kernel void pk_short(const device float4 *qkv, const device float *rel,
                     device float4 *y, constant uint *p,
                     uint2 group [[threadgroup_position_in_grid]], uint lane [[thread_index_in_simdgroup]]) {
    const uint rows = p[0], stride = p[1] / 4, plane = ((rows + 7) / 8 * 8) * stride;
    const uint col = (p[2] + group.x) * 32 + lane, pos = group.y * stride + col;
    if (group.y >= p[3]) {
        y[pos] = 0;
        return;
    }
    const float4 q = qkv[pos];
    float score = -FLT_MAX;
    for (uint j = 0; j < rows; ++j) {
        const float content = simd_sum(dot(qkv[plane + j * stride + col], q));
        if (j == lane) score = pk_score(rel, p, group.x, group.y, j, content);
    }
    const float weight = exp(score - simd_max(score));
    const float inv = 1.0f / simd_sum(weight);
    float4 out = 0;
    for (uint j = 0; j < rows; ++j)
        out += qkv[2 * plane + j * stride + col] * simd_shuffle(weight, ushort(j));
    y[pos] = out * inv;
}

// Eight queries at a time, with online softmax over blocks of 64 keys.
// The packed inputs have zero rows up to the next 8x8 matrix boundary.
kernel void pk_attention(const device float *qkv, const device float *rel,
                         device float4 *y, constant uint *p,
                         uint2 group [[threadgroup_position_in_grid]],
                         uint sg [[simdgroup_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]]) {
    const uint rows = p[0], d = p[1], plane = ((rows + 7) / 8 * 8) * d;
    const uint head = (p[2] + group.x) * 128, row = group.y * 8 + sg;
    const uint tid = sg * 32 + lane, col = sg * 8;
    const device float *q = qkv + group.y * 8 * d + head;
    const device float *k = qkv + plane + head, *v = qkv + 2 * plane + head;
    threadgroup float4 output[8 * 32];
    threadgroup float scores[8 * 64];
    output[tid] = 0;
    float peak = -FLT_MAX / 2, total = 0;
    // Skip whole tiles outside the union of these eight queries' bands.
    const uint base = group.y * 8, radius = p[7];
    const uint first = base > radius ? (base - radius) / 64 * 64 : 0;
    const uint end = min(rows, base + 8 + radius);
    for (uint start = first; start < end; start += 64) {
        const uint count = min(64u, rows - start);
        simdgroup_float8x8 dot = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);
        if (col < count) {
            for (uint i = 0; i < 128; i += 8) {
                simdgroup_float8x8 a, b;
                simdgroup_load(a, q + i, d);
                simdgroup_load(b, k + (start + col) * d + i, d, ulong2(0), true);
                simdgroup_multiply_accumulate(dot, a, b, dot);
            }
        }
        simdgroup_store(dot, scores + col, 64);
        threadgroup_barrier(mem_flags::mem_threadgroup);
        const uint j = start + lane * 2;
        float2 s = float2(pk_score(rel, p, group.x, row, j, scores[2 * tid]),
                          pk_score(rel, p, group.x, row, j + 1, scores[2 * tid + 1]));
        const float next = simd_max(max(peak, max(s.x, s.y)));
        const float old = exp(peak - next);
        const float2 weights = exp(s - next);
        peak = next;
        total = total * old + simd_sum(weights.x + weights.y);
        scores[2 * tid] = weights.x;
        scores[2 * tid + 1] = weights.y;
        output[tid] *= old;
        threadgroup_barrier(mem_flags::mem_threadgroup);
        for (uint c = col; c < 128; c += 64) {
            simdgroup_float8x8 acc;
            simdgroup_load(acc, (threadgroup float *)output + c, 128);
            for (uint i = 0; i < count; i += 8) {
                simdgroup_float8x8 a, b;
                simdgroup_load(a, scores + i, 64);
                simdgroup_load(b, v + (start + i) * d + c, d);
                simdgroup_multiply_accumulate(acc, a, b, acc);
            }
            simdgroup_store(acc, (threadgroup float *)output + c, 128);
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
    }
    if (row < rows) y[(row * d + head) / 4 + lane] = output[tid] * (total == 0 ? 0.0f : 1.0f / total);
}
