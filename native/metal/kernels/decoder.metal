#include <metal_stdlib>
using namespace metal;

// Preserve the one-token Q8_0 dot products when verifying a proposed prefix.
// Each SIMD group owns eight blocks per 1024 inputs. Multiply eight tokens
// by eight outputs, scaling only after the same eight products as mm_partial.
inline float2 dec_add(float2 a, float2 b) { return fma(a, 1.0f, b); }

[[max_total_threads_per_threadgroup(128)]]
kernel void dec_batch_q8(const device MMQ8 *w, const device float *x, device float *y,
                         constant MMShape &p, uint2 group [[threadgroup_position_in_grid]],
                         uint tid [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                         uint sg [[simdgroup_index_in_threadgroup]]) {
    threadgroup float indices[64];
    const uint2 pos = mm_position(indices, tid, 128);
    const uint a = pos.x, b = pos.y;
    const uint row = group.y * 8, col = group.x * 8;
    const uint blocks = p.k / 32;
    const device MMQ8 *weights = w + ulong(min(col + a, p.n - 1)) * blocks;
    const device float *x0 = x + ulong(min(row + b, p.m - 1)) * p.k;
    const device float *x1 = x + ulong(min(row + b + 1, p.m - 1)) * p.k;
    float2 partial[8];
    for (uint i = 0; i < 8; ++i) {
        float2 sums[4] = {};
        for (uint block = sg * 8 + i; block < blocks; block += 32) {
            const device MMQ8 &q = weights[block];
            for (uint j = 0; j < 4; ++j) {
                const char2 pair = as_type<char2>(*(const device ushort *)(q.q + 8 * j + b));
                const uint k = block * 32 + j * 8 + a;
                simdgroup_half8x8 wa;
                simdgroup_float8x8 xb;
                wa.thread_elements()[0] = half(pair.x);
                wa.thread_elements()[1] = half(pair.y);
                xb.thread_elements()[0] = x0[k];
                xb.thread_elements()[1] = x1[k];
                simdgroup_float8x8 dot = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);
                simdgroup_multiply_accumulate(dot, wa, xb, dot);
                for (uint t = 0; t < 2; ++t)
                    sums[j][t] = fma(dot.thread_elements()[t], float(q.d), sums[j][t]);
            }
        }
        partial[i] = dec_add(dec_add(sums[0], sums[1]), dec_add(sums[2], sums[3]));
    }
    // Reproduce both simd_sum trees. Explicit rounding keeps fast math
    // from reassociating additions across independent blocks.
    for (uint i = 0; i < 4; ++i) partial[i] = dec_add(partial[2 * i], partial[2 * i + 1]);
    threadgroup float2 outer[4][32];
    outer[sg][lane] = dec_add(dec_add(partial[0], partial[1]), dec_add(partial[2], partial[3]));
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (sg == 0 && col + a < p.n) {
        const float2 v = dec_add(dec_add(outer[0][lane], outer[1][lane]), dec_add(outer[2][lane], outer[3][lane]));
        for (uint i = 0; i < 2 && row + b + i < p.m; ++i)
            y[ulong(row + b + i) * p.n + col + a] = v[i];
    }
}

// Adapted from llama.blood's ops and tiled causal attention kernels (MIT).
// A Q8_0 row is a sequence of 32 signed bytes, each block preceded by a half scale.
kernel void dec_embed(device const uint *ids, device const uchar *table, device float *x,
                      constant uint *args, uint2 gid [[thread_position_in_grid]]) {
    const uint width = args[0], kind = args[1];
    if (gid.x >= width) return;
    const ulong i = ulong(ids[gid.y]) * width + gid.x;
    float a;
    if (kind == 8) {
        device const uchar *b = table + (i / 32) * 34;
        a = float(*(device const half *)b) * float(((device const char *)(b + 2))[i % 32]);
    } else if (kind == 1) {
        a = float(((device const half *)table)[i]);
    } else {
        a = ((device const float *)table)[i];
    }
    x[gid.y * width + gid.x] = a;
}

kernel void dec_copy(device const float4 *src, device float4 *dst, constant uint &n,
                     uint i [[thread_position_in_grid]]) {
    if (i < n) dst[i] = src[i];
}

// Round the normalized values before applying the learned weights. Metal fast
// math can otherwise reassociate the two products and change the next half cast.
inline float4 dec_normalize(float4 x, float scale, float4 weight) {
    return fma(x, scale, 0.0f) * weight;
}

// One float4 per thread. Fuse residual addition with the next pre-normalization.
kernel void dec_rms(device float4 *x, device const float4 *residual, device const float4 *weight,
                    device float4 *out, constant uint *args, uint row [[threadgroup_position_in_grid]],
                    uint t [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                    uint sg [[simdgroup_index_in_threadgroup]]) {
    threadgroup float partial[32];
    const uint width = args[0], i = row * (width / 4) + t;
    float4 a = x[i];
    if (args[2]) {
        a += residual[i];
        x[i] = a;
    }
    const float local = simd_sum(dot(a, a));
    if (lane == 0) partial[sg] = local;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    const float total = simd_sum(lane < width / 128 ? partial[lane] : 0.0f);
    const float scale = 1.0f / sqrt(total / float(width) + as_type<float>(args[1]));
    out[i] = dec_normalize(a, scale, weight[t]);
}

// One SIMD group covers one 128-wide Q or K head. Qwen's temporal, height
// and width positions coincide for ASR, so RoPE pairs the two 64-value halves.
kernel void dec_heads(device float4 *q, device const float4 *k, device const float4 *v,
                      device const float4 *wq, device const float4 *wk,
                      device half4 *keys, device half4 *values, constant uint *args,
                      uint2 group [[threadgroup_position_in_grid]], uint lane [[thread_index_in_simdgroup]]) {
    const uint heads = args[0], kv_heads = args[1], rows = args[2], past = args[3];
    const bool query = group.x < heads;
    const uint head = query ? group.x : group.x - heads;
    const uint i = (group.y * (query ? heads : kv_heads) + head) * 32 + lane;
    const float4 a = query ? q[i] : k[i];
    const float scale = 1.0f / sqrt(simd_sum(dot(a, a)) / 128.0f + as_type<float>(args[4]));
    const float4 x = dec_normalize(a, scale, query ? wq[lane] : wk[lane]);
    const float4 y = simd_shuffle_xor(x, 16);
    const uint pos = past + group.y;
    const float4 pair = float4((lane % 16) * 4) + float4(0, 1, 2, 3);
    const float4 theta = float(pos) * pow(float4(as_type<float>(args[5])), pair * (-2.0f / 128.0f));
    const float4 rotated = lane < 16 ? x * cos(theta) - y * sin(theta) : y * sin(theta) + x * cos(theta);
    if (query) {
        q[i] = rotated;
    } else {
        const uint dst = (pos * kv_heads + head) * 32 + lane;
        keys[dst] = half4(rotated);
        values[dst] = half4(v[i]);
        // Complete only the last 8-row tile. Future steps overwrite this padding.
        if (group.y + 1 == rows) {
            for (uint t = pos + 1; t % 8 != 0; ++t) {
                const uint j = (t * kv_heads + head) * 32 + lane;
                keys[j] = half4(0);
                values[j] = half4(0);
            }
        }
    }
}

// One threadgroup handles eight queries of a head. Stream K/V in chunks of
// 64 positions, keeping the running softmax and output in threadgroup memory.
// As in the reference prefill, Q/K/V are half, scores and accumulators float.
kernel void dec_attention(device const float4 *q, device const half *keys, device const half *values,
                          device float4 *out, constant uint *args, uint2 group [[threadgroup_position_in_grid]],
                          uint sg [[simdgroup_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]]) {
    const uint heads = args[0], kv_heads = args[1], rows = args[2], past = args[3];
    const uint head = group.x, first = group.y * 8;
    const uint kv_head = head / (heads / kv_heads), stride = 128 * kv_heads;
    const uint end = past + min(first + 8, rows);
    threadgroup half4 query[8 * 32];
    threadgroup float scores[8 * 64];
    threadgroup float4 output[8 * 32];
    float peak[2] = {-FLT_MAX, -FLT_MAX}, sum[2] = {};
    for (uint j = 0; j < 2; ++j) {
        const uint r = sg + 4 * j, row = first + r;
        query[r * 32 + lane] = row < rows ? half4(q[(row * heads + head) * 32 + lane]) : half4(0);
        output[r * 32 + lane] = float4(0);
    }
    threadgroup_barrier(mem_flags::mem_threadgroup);
    for (uint start = 0; start < end; start += 64) {
        const uint n = min(64u, end - start);
        const uint base = start * stride + kv_head * 128;
        for (uint col = sg * 8; col < n; col += 32) {
            simdgroup_float8x8 acc = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);
            for (uint d = 0; d < 128; d += 8) {
                simdgroup_half8x8 a, b;
                simdgroup_load(a, (threadgroup half *)query + d, 128);
                simdgroup_load(b, keys + base + col * stride + d, stride, ulong2(0), true);
                simdgroup_multiply_accumulate(acc, a, b, acc);
            }
            simdgroup_store(acc, scores + col, 64);
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        for (uint j = 0; j < 2; ++j) {
            const uint r = sg + 4 * j;
            const uint valid = min(n, past + first + r + 1 - start);
            const uint i = r * 64 + 2 * lane;
            float2 s;
            s.x = 2 * lane < valid ? scores[i] * (1.0f / sqrt(128.0f)) : -FLT_MAX;
            s.y = 2 * lane + 1 < valid ? scores[i + 1] * (1.0f / sqrt(128.0f)) : -FLT_MAX;
            const float m = simd_max(max(peak[j], max(s.x, s.y)));
            const float f = exp(peak[j] - m);
            const float2 w = exp(s - m);
            peak[j] = m;
            sum[j] = sum[j] * f + simd_sum(w.x + w.y);
            scores[i] = w.x;
            scores[i + 1] = w.y;
            output[r * 32 + lane] *= f;
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        for (uint d = sg * 8; d < 128; d += 32) {
            simdgroup_float8x8 acc;
            simdgroup_load(acc, (threadgroup float *)output + d, 128);
            for (uint col = 0; col < n; col += 8) {
                simdgroup_float8x8 p;
                simdgroup_half8x8 v;
                simdgroup_load(p, scores + col, 64);
                simdgroup_load(v, values + base + col * stride + d, stride);
                simdgroup_multiply_accumulate(acc, p, v, acc);
            }
            simdgroup_store(acc, (threadgroup float *)output + d, 128);
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
    }
    for (uint j = 0; j < 2; ++j) {
        const uint r = sg + 4 * j, row = first + r;
        if (row < rows) out[(row * heads + head) * 32 + lane] = output[r * 32 + lane] * (1.0f / sum[j]);
    }
}

// The Metal vector path splits a head into 32 partial sums, each reading
// 32 consecutive keys at a time. Longer contexts use 2 or 4 interleaved streams.
struct dec_sum { float4 value; float peak, total; };

template <uint Width>
inline dec_sum dec_stream(device const half4 *keys, device const half4 *values,
                          float4 query, uint base, uint stride, uint lane,
                          uint first, uint streams, uint end) {
    float peak = -FLT_MAX, total = 0;
    float4 accum = 0;
    for (uint start = first * 32; start < end; start += streams * 1024) {
        const uint n = min(32u, end - start);
        // Issue independent cache reads together, preserving the order of
        // every dot product and weighted sum. Never load a masked position.
        const uint full = n / Width * Width;
        float score = -FLT_MAX;
        for (uint t = 0; t < full; t += Width) {
            for (uint j = 0; j < Width; ++j) {
                const float4 key = float4(keys[base + (start + t + j) * stride]);
                const float dotp = simd_sum(dot(key, query));
                if (lane == t + j) score = dotp * (1.0f / sqrt(128.0f));
            }
        }
        for (uint t = full; t < n; ++t) {
            const float4 key = float4(keys[base + (start + t) * stride]);
            const float dotp = simd_sum(dot(key, query));
            if (lane == t) score = dotp * (1.0f / sqrt(128.0f));
        }
        const float top = simd_max(max(peak, score));
        const float factor = exp(peak - top), w = exp(score - top);
        accum = fma(accum, factor, 0.0f);
        for (uint t = 0; t < full; t += Width) {
            for (uint j = 0; j < Width; ++j) {
                accum += float4(values[base + (start + t + j) * stride]) * simd_shuffle(w, t + j);
            }
        }
        for (uint t = full; t < n; ++t) {
            accum += float4(values[base + (start + t) * stride]) * simd_shuffle(w, t);
        }
        total = total * factor + simd_sum(w);
        peak = top;
    }
    return { accum, peak, total };
}

inline dec_sum dec_merge(dec_sum a, dec_sum b) {
    const float peak = max(a.peak, b.peak);
    const float x = exp(a.peak - peak), y = exp(b.peak - peak);
    return { a.value * x + b.value * y, peak, a.total * x + b.total * y };
}

// Dot products and a final parallel reduction for short prompts and token steps.
template <uint Width>
kernel void dec_step(device const float4 *q, device const half4 *keys, device const half4 *values,
                     device float4 *out, constant uint *args, uint2 group [[threadgroup_position_in_grid]],
                     uint sg [[simdgroup_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                     uint parts [[simdgroups_per_threadgroup]]) {
    threadgroup float4 partial[32][33];
    threadgroup float2 stats[32];
    const uint heads = args[0], kv_heads = args[1], end = args[3] + group.y + 1;
    const uint idx = (group.y * heads + group.x) * 32;
    const uint base = group.x / (heads / kv_heads) * 32 + lane;
    const uint stride = kv_heads * 32;
    const float4 query = float4(half4(q[idx + lane]));
    const uint streams = args[2];
    dec_sum sums[4];
    for (uint i = 0; i < streams; ++i)
        sums[i] = dec_stream<Width>(keys, values, query, base, stride, lane, sg * streams + i, streams, end);
    for (uint d = streams / 2; d > 0; d /= 2)
        for (uint i = 0; i < d; ++i)
            sums[i] = dec_merge(sums[i], sums[i + d]);
    partial[sg][lane] = sums[0].value;
    if (lane == 0) stats[sg] = float2(sums[0].peak, sums[0].total);
    threadgroup_barrier(mem_flags::mem_threadgroup);
    const float2 s = lane < parts ? stats[lane] : float2(-FLT_MAX, 0);
    const float f = exp(s.x - simd_max(s.x));
    const float inv = 1.0f / simd_sum(s.y * f);
    for (uint i = sg; i < 32; i += parts) {
        const float4 a = lane < parts ? partial[lane][i] : float4(0);
        const float4 r = simd_sum(a * f);
        if (lane == 0) out[idx + i] = r * inv;
    }
}

#define DEC_STEP(NAME, WIDTH) template [[host_name(NAME)]] kernel void dec_step<WIDTH>( \
    const device float4 *, const device half4 *, const device half4 *, device float4 *, \
    constant uint *, uint2, uint, uint, uint);
DEC_STEP("dec_step", 1)
DEC_STEP("dec_step_one", 8)
#undef DEC_STEP

template <typename T>
inline T dec_swiglu_value(T gate, T up) {
    return gate / (1.0f + exp(-gate)) * up;
}

// Each group computes two gate columns and their matching up columns.
// The two matrices need not be adjacent. Keep both Q8_0 reductions in float.
kernel void dec_gate_pair(const device MMQ8 *gate, const device MMQ8 *up,
                          const device float *x, device float2 *out, constant uint *args,
                          uint group [[threadgroup_position_in_grid]], uint tid [[thread_index_in_threadgroup]],
                          uint lane [[thread_index_in_simdgroup]]) {
    threadgroup float4 partial[4];
    const float2 g = mm_partial(gate, x, args[0], args[1], group * 2, tid);
    const float2 u = mm_partial(up, x, args[0], args[1], group * 2, tid);
    const float4 sum = simd_sum(float4(g, u));
    if (lane == 0) partial[tid / 32] = sum;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (tid < 32) {
        const float4 s = simd_sum(lane < 4 ? partial[lane] : float4(0));
        if (lane == 0) out[group] = dec_swiglu_value(s.xy, s.zw);
    }
}

kernel void dec_swiglu(device float4 *gate, device const float4 *up, constant uint &n,
                       uint i [[thread_position_in_grid]]) {
    if (i >= n) return;
    gate[i] = dec_swiglu_value(gate[i], up[i]);
}

// First equal maximum wins, including ties between SIMD groups.
kernel void dec_argmax(device const float *logits, device uint *ids, constant uint &vocab,
                       uint row [[threadgroup_position_in_grid]],
                       uint t [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                       uint sg [[simdgroup_index_in_threadgroup]]) {
    logits += ulong(row) * vocab;
    threadgroup float maxima[32];
    threadgroup uint indices[32];
    uint index = t < vocab ? t : 0;
    float best = logits[index];
    for (uint i = t + 1024; i < vocab; i += 1024) {
        const float x = logits[i];
        if (x > best) { best = x; index = i; }
    }
    const float m = simd_max(best);
    const uint id = simd_min(best == m ? index : UINT_MAX);
    if (lane == 0) { maxima[sg] = m; indices[sg] = id; }
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (sg == 0) {
        const float top = simd_max(maxima[lane]);
        const uint winner = simd_min(maxima[lane] == top ? indices[lane] : UINT_MAX);
        if (lane == 0) ids[row] = winner;
    }
}
