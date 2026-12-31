#include <metal_stdlib>
using namespace metal;

inline float wh_sum(float v, threadgroup float *partial, uint tid, uint lane) {
    const float sum = simd_sum(v);
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (lane == 0) partial[tid / 32] = sum;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    return simd_sum(lane < 8 ? partial[lane] : 0.0f);
}

// Fuse residual addition with register-cached LayerNorm. Keeps exact float
// addition order of enc_residual + enc_norm while reading x once.
kernel void wh_norm(device float4 *x, const device float4 *delta, const device float4 *res_bias,
                    const device float4 *weight, const device float4 *bias, device float4 *y,
                    constant uint *p, uint row [[threadgroup_position_in_grid]],
                    uint tid [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]]) {
    threadgroup float partial[8];
    const uint w4 = p[0] / 4, start = row * w4;
    const bool add = p[1] != 0;
    float4 cached[4];
    float4 sum = 0;
    uint k = 0;
    for (uint j = tid; j < w4; j += 256, ++k) {
        float4 v = x[start + j];
        if (add) {
            volatile float4 d = delta[start + j] + res_bias[j];
            volatile float4 updated = v + d;
            v = updated;
            x[start + j] = v;
        }
        if (k < 4) cached[k] = v;
        sum += v;
    }
    const float mean = wh_sum(dot(sum, float4(1)), partial, tid, lane) / float(p[0]);
    float squares = 0;
    k = 0;
    for (uint j = tid; j < w4; j += 256, ++k) {
        const float4 v = k < 4 ? cached[k] : x[start + j];
        const float4 centered = v - mean;
        squares += dot(centered, centered);
    }
    const float variance = wh_sum(squares, partial, tid, lane) / float(p[0]);
    const float scale = rsqrt(variance + 1e-5f);
    k = 0;
    for (uint j = tid; j < w4; j += 256, ++k) {
        const float4 v = k < 4 ? cached[k] : x[start + j];
        y[start + j] = ((v - mean) * scale) * weight[j] + bias[j];
    }
}

// Write head-major [head, capacity, 64] binary16 KV planes. Supports both
// interleaved [rows, 2*width] fused KV outputs (src_stride = 2*w4) and
// separate K/V buffers (src_stride = w4). K has no bias.
kernel void wh_cache(const device float4 *k, const device float4 *v, const device float4 *bias,
                     device half4 *keys, device half4 *values, constant uint *p,
                     uint i [[thread_position_in_grid]]) {
    if (i >= p[0]) return;
    const uint w4 = p[1], src_stride = p[2], capacity = p[3], past = p[4];
    const uint row = i / w4;
    const uint col = i % w4;
    const uint head = col / 16;
    const uint hcol = col % 16;
    const uint src = row * src_stride + col;
    const uint dst = (head * capacity + past + row) * 16 + hcol;
    keys[dst] = half4(k[src]);
    values[dst] = half4(v[src] + bias[col]);
}

// One threadgroup per query and 64-channel head. Cached KV planes are
// head-major [head, capacity, 64] half (128 B stride per position). Direct
// SOT-only language detection reads single-row [head, 64] float projections.
template <typename KV, uint Keys>
inline void wh_tile(const device float4 *q, const device float4 *bias,
                    const device KV *k, const device KV *v, const device float4 *vb,
                    device float4 *out, constant uint *p, uint2 group,
                    uint lane, uint sg, uint parts,
                    threadgroup float4 *partials, threadgroup float2 *stats) {
    constexpr uint lanes = 32 / Keys, cols = 16 / lanes;
    constexpr bool direct = sizeof(KV) == sizeof(float4);
    const uint x = lane % lanes, y = lane / lanes;
    const uint q_stride = p[0] * 16, head_off = group.x * 16;
    const uint base = group.y * q_stride + head_off;
    const uint kv_base = direct ? head_off : (group.x * p[4] * 16);
    const uint kv_stride = direct ? p[4] : 16;
    const uint end = p[1] ? p[1] : (p[2] + group.y + 1);
    float4 query[cols], sum[cols];
    for (uint c = 0; c < cols; ++c) {
        const uint col = x + c * lanes;
        query[c] = float4(half4(q[base + col] + bias[head_off + col]));
        sum[c] = 0;
    }
    float peak = -FLT_MAX, total = 0;
    for (uint first = sg * 32; first < end; first += parts * 32) {
        const uint count = min(32u, end - first);
        float score = -FLT_MAX;
        for (uint i = 0; i < count; i += Keys) {
            const uint offset = kv_base + (first + i + y) * kv_stride + x;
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
            const uint col = x + c * lanes;
            float4 local = 0;
            for (uint i = 0; i < count; i += Keys) {
                const float w = simd_shuffle(weight, ushort(i + y));
                if (i + y < count) {
                    float4 a = float4(v[kv_base + (first + i + y) * kv_stride + col]);
                    if (direct) a += vb[head_off + col];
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

// Elementwise float copy without 16-byte alignment constraints (vocab = 51865).
kernel void wh_copy(const device float *src, device float *dst, constant uint &n,
                    uint i [[thread_position_in_grid]]) {
    if (i < n) dst[i] = src[i];
}

// Compute softmax probability of one token (e.g. <|nospeech|>) on the GPU.
kernel void wh_prob(const device float *logits, device float *out, constant uint *p,
                    uint t [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                    uint sg [[simdgroup_index_in_threadgroup]]) {
    threadgroup float maxima[32];
    threadgroup float sums[32];
    const uint vocab = p[0], target = p[1];
    float best = -INFINITY;
    for (uint i = t; i < vocab; i += 1024) {
        const float x = logits[i];
        if (x > best) best = x;
    }
    const float m = simd_max(best);
    if (lane == 0) maxima[sg] = m;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (sg == 0) {
        const float top = simd_max(maxima[lane]);
        if (lane == 0) maxima[0] = top;
    }
    threadgroup_barrier(mem_flags::mem_threadgroup);
    const float peak = maxima[0];
    const float val = target < vocab ? logits[target] : -INFINITY;
    if (!isfinite(peak) || !isfinite(val)) {
        if (t == 0) out[0] = 0.0f;
        return;
    }
    float acc = 0.0f;
    for (uint i = t; i < vocab; i += 1024) {
        const float x = logits[i];
        if (isfinite(x)) acc += precise::exp(x - peak);
    }
    const float s = simd_sum(acc);
    if (lane == 0) sums[sg] = s;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (sg == 0) {
        const float total = simd_sum(sums[lane]);
        if (lane == 0) out[0] = precise::exp(val - peak) / total;
    }
}

inline void wh_reduce_chunk(float mx, uint idx, float sm, uint lane, uint sg,
                            threadgroup float *maxima, threadgroup uint *indices, threadgroup float *sums,
                            threadgroup float &out_mx, threadgroup uint &out_idx, threadgroup float &out_sum) {
    const float m = simd_max(mx);
    const uint id = simd_min(mx == m ? idx : UINT_MAX);
    const float s = simd_sum(isfinite(mx) ? sm * exp(mx - m) : 0.0f);
    if (lane == 0) { maxima[sg] = m; indices[sg] = id; sums[sg] = s; }
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (sg == 0) {
        const float pm = lane < 8 ? maxima[lane] : -INFINITY;
        const uint pi = lane < 8 ? indices[lane] : UINT_MAX;
        const float ps = lane < 8 ? sums[lane] : 0.0f;
        const float top = simd_max(pm);
        const uint winner = simd_min(pm == top ? pi : UINT_MAX);
        const float total = simd_sum(isfinite(pm) ? ps * exp(pm - top) : 0.0f);
        if (lane == 0) { out_mx = top; out_idx = winner; out_sum = total; }
    }
    threadgroup_barrier(mem_flags::mem_threadgroup);
}

// Stage 1 of greedy Whisper token selection: 32 threadgroups x 256 threads
// scan logits[0..vocab) once with online softmax, producing per-chunk
// (max, first-equal argmax, sum_exp) for both text and timestamp partitions.
kernel void wh_pick_part(const device float *logits, const device uint *suppress,
                         const device uint *ts_state, device float4 *part, constant uint *p,
                         uint gid [[threadgroup_position_in_grid]],
                         uint t [[thread_index_in_threadgroup]],
                         uint lane [[thread_index_in_simdgroup]], uint sg [[simdgroup_index_in_threadgroup]]) {
    threadgroup float maxima[8];
    threadgroup uint indices[8];
    threadgroup float sums[8];
    threadgroup float sh_mx, sh_sum;
    threadgroup uint sh_idx;

    const uint vocab = p[0], start = p[1], eos = p[2], step = p[3];
    const bool timed = p[4] != 0;
    const uint initial_cap = p[5];

    const uint last_ts_flag = (timed && step > 0) ? ts_state[0] : 0u;
    const uint prev_ts_flag = (timed && step > 0) ? ts_state[1] : 0u;
    const uint last_ts_id   = (timed && step > 0) ? ts_state[2] : 0u;
    const bool must_text    = timed && step > 0 && last_ts_flag && (step < 2 || prev_ts_flag);

    uint text_lo = 0, text_hi = start;
    uint ts_lo = start, ts_hi = vocab;
    if (timed) {
        if (step == 0) {
            text_hi = 0;
            ts_hi = min(initial_cap, vocab);
        } else if (must_text) {
            text_hi = start - 1;
            ts_hi = start;
        } else {
            text_lo = last_ts_flag ? eos : 0u;
            text_hi = start - 1;
            if (last_ts_id >= start) {
                const uint lo = last_ts_flag ? last_ts_id : (last_ts_id + 1);
                ts_lo = min(lo, vocab);
            }
        }
    }

    const uint chunk = (vocab + 31u) / 32u;
    const uint lo = gid * chunk;
    const uint hi = min(vocab, lo + chunk);

    float t_max = -INFINITY, s_max = -INFINITY;
    float t_sum = 0.0f, s_sum = 0.0f;
    uint t_idx = UINT_MAX, s_idx = UINT_MAX;
    for (uint i = lo + t; i < hi; i += 256) {
        const bool in_text = i >= text_lo && i < text_hi;
        const bool in_ts = i >= ts_lo && i < ts_hi;
        if (!in_text && !in_ts) continue;
        if ((suppress[i >> 5] >> (i & 31)) & 1u) continue;
        const float x = logits[i];
        if (!isfinite(x)) continue;
        if (in_text) {
            if (x > t_max) {
                t_sum = isfinite(t_max) ? t_sum * exp(t_max - x) + 1.0f : 1.0f;
                t_max = x;
                t_idx = i;
            } else {
                t_sum += exp(x - t_max);
            }
        } else {
            if (x > s_max) {
                s_sum = isfinite(s_max) ? s_sum * exp(s_max - x) + 1.0f : 1.0f;
                s_max = x;
                s_idx = i;
            } else {
                s_sum += exp(x - s_max);
            }
        }
    }

    wh_reduce_chunk(t_max, t_idx, t_sum, lane, sg, maxima, indices, sums, sh_mx, sh_idx, sh_sum);
    if (t == 0) part[gid * 2 + 0] = float4(sh_mx, as_type<float>(sh_idx), sh_sum, 0.0f);
    wh_reduce_chunk(s_max, s_idx, s_sum, lane, sg, maxima, indices, sums, sh_mx, sh_idx, sh_sum);
    if (t == 0) part[gid * 2 + 1] = float4(sh_mx, as_type<float>(sh_idx), sh_sum, 0.0f);
}

// Stage 2: one 32-lane SIMD group merges the 32 chunks, applies the timestamp
// mass rule, computes log_softmax(winner), writes next_id/out, and updates ts_state.
kernel void wh_pick_finish(const device float4 *part, device uint *ts_state,
                           device uint *next_id, device float4 *out, constant uint *p,
                           uint lane [[thread_index_in_simdgroup]]) {
    const uint vocab = p[0], start = p[1], step = p[3];
    const bool timed = p[4] != 0;
    const uint last_ts_flag = (timed && step > 0) ? ts_state[0] : 0u;
    const uint prev_ts_flag = (timed && step > 0) ? ts_state[1] : 0u;
    const bool must_text = timed && step > 0 && last_ts_flag && (step < 2 || prev_ts_flag);
    const bool check_mass = timed && step > 0 && !must_text;

    const float4 pt = part[lane * 2 + 0];
    const float4 ps = part[lane * 2 + 1];

    const float text_max = simd_max(pt.x);
    const uint text_win = simd_min(pt.x == text_max ? as_type<uint>(pt.y) : UINT_MAX);
    const float text_sum = simd_sum(isfinite(pt.x) ? pt.z * precise::exp(pt.x - text_max) : 0.0f);

    const float ts_max = simd_max(ps.x);
    const uint ts_win = simd_min(ps.x == ts_max ? as_type<uint>(ps.y) : UINT_MAX);
    const float ts_sum = simd_sum(isfinite(ps.x) ? ps.z * precise::exp(ps.x - ts_max) : 0.0f);

    if (lane != 0) return;

    bool force_ts = false;
    if (check_mass && isfinite(ts_max)) {
        const float mass = ts_max + precise::log(ts_sum);
        if (mass > text_max) force_ts = true;
    }

    float best_val;
    uint best_idx;
    if (force_ts) {
        best_val = ts_max;
        best_idx = ts_win;
    } else if (text_max >= ts_max) {
        best_val = text_max;
        best_idx = text_win;
    } else {
        best_val = ts_max;
        best_idx = ts_win;
    }

    const bool valid = isfinite(best_val) && best_idx < vocab;
    float logprob = 0.0f;
    if (valid) {
        float total;
        if (force_ts) {
            total = ts_sum;
        } else if (best_val == text_max) {
            total = text_sum + (isfinite(ts_max) ? ts_sum * precise::exp(ts_max - text_max) : 0.0f);
        } else {
            total = ts_sum + (isfinite(text_max) ? text_sum * precise::exp(text_max - ts_max) : 0.0f);
        }
        const float log_z = best_val + precise::log(total);
        logprob = fma(best_val, 1.0f, -log_z);
    }

    const uint chosen = valid ? best_idx : 0u;
    next_id[0] = chosen;
    out[0] = float4(as_type<float>(chosen), logprob, valid ? 1.0f : 0.0f, 0.0f);
    if (timed) {
        ts_state[1] = (step == 0) ? 0u : last_ts_flag;
        ts_state[0] = (valid && chosen >= start) ? 1u : 0u;
        if (step == 0) ts_state[2] = (valid && chosen >= start) ? chosen : 0u;
        else if (valid && chosen >= start) ts_state[2] = chosen;
    }
}

// One encoded audio window is reused at every generated token. For each
// 64-channel head, pack 32 bytes per frame followed by one half scale per
// frame. K and V have independent scales. Time is contiguous within a head.
kernel void wh_pack_audio(const device float2 *k, const device float2 *v, const device float2 *bias,
                          device uchar *cache, constant uint *p, uint gid [[thread_position_in_grid]],
                          uint lane [[thread_index_in_simdgroup]]) {
    const uint rows = p[0], heads = p[1], capacity = p[2];
    const uint row = gid / 32 / heads, head = gid / 32 % heads;
    if (row >= rows) return;
    const uint index = head * capacity + row, size = heads * capacity;
    for (uint i = 0; i < 2; ++i) {
        const float2 x = i == 0 ? k[gid] : v[gid] + bias[head * 32 + lane];
        const float peak = simd_max(max(abs(x.x), abs(x.y)));
        const float2 scaled = x * (7.0f / max(1e-12f, peak));
        const uint2 q = uint2(clamp(rint(scaled), -7.0f, 7.0f) + 8.0f);
        device uchar *dst = cache + i * size * 34;
        dst[index * 32 + lane] = uchar(q.x | (q.y << 4));
        if (lane == 0) ((device half *)(dst + size * 32))[index] = half(peak / 7.0f);
    }
}

inline float2 wh_pair(uchar code) {
    return float2(code & 15, code >> 4) - 8.0f;
}

// One group per (head, window). Score only the frames actually encoded for
// that window. Each SIMD group handles a balanced slice, including the tail.
kernel void wh_read_audio(const device float2 *q, const device float2 *bias, const device uchar *cache,
                          const device uint2 *lanes, device float2 *out, constant uint *p,
                          uint2 g [[threadgroup_position_in_grid]], uint lane [[thread_index_in_simdgroup]],
                          uint sg [[simdgroup_index_in_threadgroup]], uint parts [[simdgroups_per_threadgroup]]) {
    const uint heads = p[0], cap = p[1], rows = lanes[g.y].y, size = heads * cap;
    const uint dst = (g.y * heads + g.x) * 32 + lane;
    const device uchar *keys = cache + ulong(lanes[g.y].x) * size * 68;
    const device uchar *values = keys + size * 34;
    const device half *ks = (const device half *)(keys + size * 32) + g.x * cap;
    const device half *vs = (const device half *)(values + size * 32) + g.x * cap;
    keys += g.x * cap * 32;
    values += g.x * cap * 32;
    const float2 query = (q[dst] + bias[g.x * 32 + lane]) * 0.125f;
    const uint start = rows * sg / parts, end = rows * (sg + 1) / parts;
    threadgroup float scores[1500], maxima[16], sums[16];
    threadgroup float2 partial[16][32];
    float peak = -FLT_MAX;
    for (uint t = start; t < end; ++t) {
        const float score = simd_sum(dot(query, wh_pair(keys[t * 32 + lane]))) * float(ks[t]);
        if (lane == 0) scores[t] = score;
        peak = max(score, peak);
    }
    if (lane == 0) maxima[sg] = peak;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    const float top = simd_max(lane < parts ? maxima[lane] : -FLT_MAX);
    float2 sum = 0;
    float total = 0;
    for (uint t = start; t < end; ++t) {
        const float weight = exp(scores[t] - top);
        sum += wh_pair(values[t * 32 + lane]) * (weight * float(vs[t]));
        total += weight;
    }
    partial[sg][lane] = sum;
    if (lane == 0) sums[sg] = total;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (sg == 0) {
        const float norm = simd_sum(lane < parts ? sums[lane] : 0.0f);
        float2 value = 0;
        for (uint i = 0; i < parts; ++i) value += partial[i][lane];
        out[dst] = value * (1.0f / norm);
    }
}

// Each row advances a separate transcript at the same token position.
// Publish the new key and value before this head reads its own history.
kernel void wh_batch_self(const device float4 *q, const device float4 *bias, const device float4 *k,
                          const device float4 *v, const device float4 *vb, device half4 *cache,
                          const device uint2 *lanes, device float4 *out, constant uint *p,
                          uint2 group [[threadgroup_position_in_grid]],
                          uint tid [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                          uint sg [[simdgroup_index_in_threadgroup]], uint parts [[simdgroups_per_threadgroup]]) {
    const uint width = p[0] * 16, row = group.y * width;
    device half4 *keys = cache + 2 * lanes[group.y].x * width * p[4];
    device half4 *values = keys + width * p[4];
    if (tid < 16) {
        const uint col = group.x * 16 + tid, dst = (group.x * p[4] + p[2]) * 16 + tid;
        keys[dst] = half4(k[row + col]);
        values[dst] = half4(v[row + col] + vb[col]);
    }
    threadgroup_barrier(mem_flags::mem_device);
    threadgroup float4 partials[9 * 17];
    threadgroup float2 stats[9];
    wh_tile<half4, 2>(q + row, bias, keys, values, vb, out + row, p, uint2(group.x, 0),
                      lane, sg, parts, partials, stats);
}

// Only text and EOS compete in a batch. A single group per window is
// enough to keep the GPU busy, so there is no intermediate logits pass.
kernel void wh_batch_pick(const device float *logits, const device uint *suppress, device uint *next,
                          device float *confidence, constant uint *p, uint row [[threadgroup_position_in_grid]],
                          uint t [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                          uint sg [[simdgroup_index_in_threadgroup]]) {
    threadgroup float maxima[8], sums[8], top, total;
    threadgroup uint indices[8], winner;
    uint index = UINT_MAX;
    float best = -FLT_MAX, sum = 0;
    for (uint id = t; id <= p[1]; id += 256) {
        if ((suppress[id >> 5] >> (id & 31)) & 1u) continue;
        const float x = logits[row * p[0] + id];
        if (!isfinite(x)) continue;
        if (index == UINT_MAX || x > best) {
            sum = sum * exp(best - x) + 1;
            best = x;
            index = id;
        } else {
            sum += exp(x - best);
        }
    }
    wh_reduce_chunk(best, index, sum, lane, sg, maxima, indices, sums, top, winner, total);
    if (t == 0) {
        next[row] = min(winner, p[1]);
        confidence[row] = winner == UINT_MAX ? -FLT_MAX : -log(total);
    }
}
