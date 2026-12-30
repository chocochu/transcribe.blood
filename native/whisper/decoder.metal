#include <metal_stdlib>
using namespace metal;

// Both caches contain [position, head, 64] binary16 rows. K has no bias.
// The caller offsets the destinations to the first new row.
kernel void wh_cache(const device float4 *k, const device float4 *v, const device float4 *bias,
                     device half4 *keys, device half4 *values, constant uint *p,
                     uint i [[thread_position_in_grid]]) {
    if (i >= p[0]) return;
    keys[i] = half4(k[i]);
    values[i] = half4(v[i] + bias[i % p[1]]);
}

// One threadgroup per query and 64-channel head. Each SIMD group walks
// blocks of 32 keys, accumulating its own stable softmax. Match the short
// query reduction order by splitting 32 lanes across two or four keys.
template <typename KV, uint Keys>
inline void wh_tile(const device float4 *q, const device float4 *bias,
                    const device KV *k, const device KV *v, const device float4 *vb,
                    device float4 *out, constant uint *p, uint2 group,
                    uint lane, uint sg, uint parts,
                    threadgroup float4 *partials, threadgroup float2 *stats) {
    constexpr uint lanes = 32 / Keys, cols = 16 / lanes;
    const uint x = lane % lanes, y = lane / lanes;
    const uint stride = p[0] * 16, head = group.x * 16;
    const uint base = group.y * stride + head;
    const uint end = p[1] ? p[1] : (p[2] + group.y + 1);
    float4 query[cols], sum[cols];
    for (uint c = 0; c < cols; ++c) {
        const uint col = x + c * lanes;
        query[c] = float4(half4(q[base + col] + bias[head + col]));
        sum[c] = 0;
    }
    float peak = -FLT_MAX, total = 0;
    for (uint first = sg * 32; first < end; first += parts * 32) {
        const uint count = min(32u, end - first);
        float score = -FLT_MAX;
        for (uint i = 0; i < count; i += Keys) {
            const uint offset = (first + i + y) * stride + head + x;
            float a = 0;
            if (i + y < count) {
                for (uint c = 0; c < cols; ++c)
                    a += dot(query[c], float4(k[offset + c * lanes]));
            }
            for (uint d = lanes / 2; d; d >>= 1) a += simd_shuffle_down(a, d);
            a = simd_shuffle(a, ushort(lane % Keys * lanes));
            if (lane / Keys * Keys == i && lane < count) score = a * 0.125f;
        }
        const float next = simd_max(max(peak, score));
        const float old = exp(peak - next), weight = exp(score - next);
        total = total * old + simd_sum(weight);
        for (uint c = 0; c < cols; ++c) {
            const uint col = head + x + c * lanes;
            float4 local = 0;
            for (uint i = 0; i < count; i += Keys) {
                const float w = simd_shuffle(weight, ushort(i + y));
                if (i + y < count) {
                    float4 a = float4(v[(first + i + y) * stride + col]);
                    if (sizeof(KV) == sizeof(float4)) a += vb[col];
                    local += a * w;
                }
            }
            local += simd_shuffle_down(local, 16);
            if (Keys == 4) local += simd_shuffle_down(local, 8);
            // The reference stores the rescaled tile before adding the next
            // block. Keep that float rounding instead of contracting to FMA.
            volatile float4 scaled = sum[c] * old;
            sum[c] = scaled + local;
        }
        peak = next;
    }
    if (y == 0) {
        for (uint c = 0; c < cols; ++c) {
            const uint col = x + c * lanes;
            if (parts == 1) out[base + col] = sum[c] * (1.0f / total);
            else partials[sg * 17 + col] = sum[c];
        }
    }
    if (parts == 1) return;
    if (lane == 0) stats[sg] = float2(peak, total);
    threadgroup_barrier(mem_flags::mem_threadgroup);
    const float2 s = lane < parts ? stats[lane] : float2(-FLT_MAX, 0);
    const float scale = exp(s.x - simd_max(s.x));
    const float inv = 1.0f / simd_sum(scale * s.y);
    for (uint j = sg; j < 16; j += parts) {
        const float4 part = lane < parts ? partials[lane * 17 + j] : float4(0);
        const float4 value = simd_sum(part * scale);
        if (lane == 0) out[base + j] = value * inv;
    }
}

kernel void wh_attention(const device float4 *q, const device float4 *bias,
                         const device half4 *keys, const device half4 *values,
                         const device float4 *vb, device float4 *out,
                         constant uint *p, uint2 group [[threadgroup_position_in_grid]],
                         uint lane [[thread_index_in_simdgroup]], uint sg [[simdgroup_index_in_threadgroup]],
                         uint parts [[simdgroups_per_threadgroup]]) {
    threadgroup float4 partials[32 * 17];
    threadgroup float2 stats[32];
    if (p[3] == 1 && p[2] == 0) {
        wh_tile<float4, 2>(q, bias, (const device float4 *)keys, (const device float4 *)values,
                           vb, out, p, group, lane, sg, parts, partials, stats);
    } else if (p[1] && p[3] > 1) {
        wh_tile<half4, 4>(q, bias, keys, values, vb, out, p, group, lane, sg, parts, partials, stats);
    } else {
        wh_tile<half4, 2>(q, bias, keys, values, vb, out, p, group, lane, sg, parts, partials, stats);
    }
}
