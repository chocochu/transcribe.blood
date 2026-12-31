#include <metal_stdlib>
using namespace metal;

// Adapted from llama.blood matmul_dec / matmul_pre and ggml Metal mul_mv /
// mul_mv_mma / mul_mm (MIT). Match the M4 reduction order and precision.
struct MMShape { uint k, n, m; };
struct MMQ8 { half d; char q[32]; };
static_assert(sizeof(MMQ8) == 34, "Q8_0 block size");

// Load 4 weights at a time. Q8 blocks have only two-byte alignment.
inline char4 mm_quants(const device char *q) {
    return as_type<char4>(ushort2(*(const device packed_ushort2 *)q));
}
inline float4 mm_load(const device MMQ8 *w, ulong i) {
    const device MMQ8 &b = w[i / 32];
    return float4(mm_quants(b.q + (i % 32))) * float(b.d);
}
inline float4 mm_load(const device half *w, ulong i) {
    return float4(*(const device packed_half4 *)(w + i));
}
inline float4 mm_load(const device float *w, ulong i) {
    return float4(*(const device packed_float4 *)(w + i));
}

// Share eight X values between two output columns and scale the partial
// dot once per Q8 block. GGML's single-row path uses this reduction order.
inline float2 mm_partial(const device MMQ8 *w, const device float *src,
                         uint k, uint n, uint first, uint tid) {
    float2 sum = 0;
    const uint part = (tid % 4) * 8, blocks = k / 32;
    for (uint block = tid / 4; block < blocks; block += 32) {
        float xv[8];
        for (uint i = 0; i < 8; ++i) xv[i] = src[block * 32 + part + i];
        for (uint f = 0; f < 2; ++f) {
            const device MMQ8 &b = w[ulong(min(first + f, n - 1)) * blocks + block];
            float d = 0;
            for (uint i = 0; i < 8; ++i) d += float(b.q[part + i]) * xv[i];
            sum[f] += d * float(b.d);
        }
    }
    return sum;
}

template <typename W>
inline float2 mm_partial(const device W *w, const device float *src,
                         uint k, uint n, uint first, uint tid) {
    float2 sum = 0;
    const ulong end = k - (k % 32);
    for (uint f = 0; f < 2; ++f) {
        const device W *weights = w + ulong(min(first + f, n - 1)) * k;
        if (k < 32) {
            if (tid == 0) for (uint i = 0; i < k; ++i) sum[f] += float(weights[i]) * src[i];
            continue;
        }
        // GGML switches to eight scalar multiplies for unaligned dense rows.
        const uint width = k % 4 == 0 ? 16 : 8;
        for (ulong i = width * tid; i < end; i += width * 128) {
            float d = 0;
            if (width == 16) {
                for (uint t = 0; t < 16; t += 4)
                    d += dot(mm_load(weights, i + t), mm_load(src, i + t));
            } else {
                for (uint t = 0; t < 8; ++t) d += float(weights[i + t]) * src[i + t];
            }
            sum[f] += d;
        }
        if (end + tid < k) sum[f] += float(weights[end + tid]) * src[end + tid];
    }
    return sum;
}

template <typename W>
kernel void mm_vector(const device W *w, const device float *x, device float *y,
                      constant MMShape &p, uint2 group [[threadgroup_position_in_grid]],
                      uint tid [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]],
                      uint2 threads [[threads_per_threadgroup]]) {
    const uint first = group.x * 2;
    const device float *src = x + ulong(group.y) * p.k;
    // Narrow dense batches use one half or quarter SIMD group per column.
    if (!is_same_v<W, MMQ8> && (threads.x == 16 || threads.x == 32)) {
        const uint width = threads.x / 2;
        const uint c = first + tid / width;
        const device W *weights = w + ulong(min(c, p.n - 1)) * p.k;
        float s = 0;
        for (ulong i = 4 * (tid % width); i < p.k; i += 4 * width)
            s += dot(mm_load(weights, i), mm_load(src, i));
        for (uint i = width / 2; i > 0; i /= 2) s += simd_shuffle_down(s, i);
        if (tid % width == 0 && c < p.n) y[ulong(group.y) * p.n + c] = s;
        return;
    }
    const float2 sum = mm_partial(w, src, p.k, p.n, first, tid);
    threadgroup float partial[2][4];
    for (uint f = 0; f < 2; ++f) {
        const float s = simd_sum(sum[f]);
        if (lane == 0) partial[f][tid / 32] = s;
    }
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (tid < 32) {
        for (uint f = 0; f < 2; ++f) {
            const float s = simd_sum(lane < 4 ? partial[f][lane] : 0.0f);
            if (lane == 0 && first + f < p.n) y[ulong(group.y) * p.n + first + f] = s;
        }
    }
}

#define MM_VECTOR(NAME, W) template [[host_name(NAME)]] kernel void mm_vector<W>( \
    const device W *, const device float *, device float *, constant MMShape &, uint2, uint, uint, uint2);
MM_VECTOR("mv_q8",  MMQ8)
MM_VECTOR("mv_f16", half)
MM_VECTOR("mv_f32", float)
#undef MM_VECTOR

// For Q8_0 matvec with k <= 512 (<= 16 blocks), two 64-thread pairs compute
// 4 output columns each (8 cols/TG) with zero idle SIMD groups and the exact
// same per-block reduction order as mm_partial.
kernel void mv_q8_512(const device MMQ8 *w, const device float *x, device float *y,
                      constant MMShape &p, uint2 group [[threadgroup_position_in_grid]],
                      uint tid [[thread_index_in_threadgroup]], uint lane [[thread_index_in_simdgroup]]) {
    const uint pair = tid / 64, ltid = tid % 64, sg = (tid / 32) & 1;
    const uint part = (ltid % 4) * 8, block = ltid / 4, blocks = p.k / 32;
    const uint first = group.x * 8 + pair * 4;
    const device float *src = x + ulong(group.y) * p.k;
    float4 sum = 0;
    if (block < blocks) {
        float xv[8];
        for (uint i = 0; i < 8; ++i) xv[i] = src[block * 32 + part + i];
        for (uint f = 0; f < 4; ++f) {
            const device MMQ8 &b = w[ulong(min(first + f, p.n - 1)) * blocks + block];
            float d = 0;
            for (uint i = 0; i < 8; ++i) d += float(b.q[part + i]) * xv[i];
            sum[f] = d * float(b.d);
        }
    }
    threadgroup float4 partial[2][2];
    const float4 s = simd_sum(sum);
    if (lane == 0) partial[pair][sg] = s;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if (sg == 0 && lane < 4) {
        const uint col = first + lane;
        if (col < p.n) y[ulong(group.y) * p.n + col] = partial[pair][0][lane] + partial[pair][1][lane];
    }
}

// Dense products can end in a partial tile. Both operands of a Q8_0
// product always span whole blocks of 32, so skip all tail checks there.
template <typename T>
inline float4 mm_tile_load(const device T *w, uint row, ulong j, uint k) {
    const device T *src = w + ulong(row) * k;
    if (j + 3 < k) return mm_load(src, j);
    float4 v = 0;
    for (uint t = 0; t < 4; ++t) if (j + t < k) v[t] = float(src[j + t]);
    return v;
}

// Four SIMD groups share 64 columns. On shorter tiles each computes 16
// columns over all rows, preserving the same sequence of 8-wide products.
template <typename W, uint Rows>
[[max_total_threads_per_threadgroup(128)]]
kernel void mm_tile(const device W *w, const device float *x, device float *y,
                    constant MMShape &p, uint2 group [[threadgroup_position_in_grid]],
                    uint tid [[thread_index_in_threadgroup]], uint sg [[simdgroup_index_in_threadgroup]]) {
    constexpr bool narrow = Rows < 32;
    constexpr uint A = narrow ? Rows / 8 : Rows / 16, B = narrow ? 2 : 4;
    constexpr uint XRows = Rows == 64 ? 2 : 1;
    threadgroup union {
        struct { half x[Rows * 32], w[64 * 32]; } tile;
        float out[Rows * 64];
    } s;
    const uint row = group.y * Rows, col = group.x * 64;
    const uint r0 = narrow ? 0 : Rows / 2 * (sg / 2), c0 = narrow ? 16 * sg : 32 * (sg % 2);
    const uint r = tid / 4, c = tid / 2;
    const uint wc = min(col + c, p.n - 1);
    // Each lane contributes 16 weights. Four lanes load each input row.
    // A 64-row tile reuses the weights for two sets of 32 input rows.
    const bool load_x = !narrow || r < Rows;
    const uint ix = ((tid % 4) * (Rows / 8) + r / 8) * 64 + (r % 8) * 8;
    const uint iw = ((tid % 2) * 16 + c / 8) * 64 + (c % 8) * (narrow ? 8 : 1);
    simdgroup_float8x8 acc[A][B];
    for (uint a = 0; a < A; ++a)
        for (uint b = 0; b < B; ++b)
            acc[a][b] = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);

    for (ulong k = 0; k < p.k; k += 32) {
        half4 xv[XRows][2], wv[4];
        if constexpr (is_same_v<W, MMQ8>) {
            // Q8_0 blocks are 2-byte aligned. Read a half-block per lane.
            const device MMQ8 &block = w[ulong(wc) * (p.k / 32) + k / 32];
            const device char *q = block.q + 16 * (tid % 2);
            for (uint i = 0; i < 4; ++i) wv[i] = half4(mm_quants(q + 4*i)) * block.d;
        } else {
            for (uint i = 0; i < 4; ++i)
                wv[i] = half4(mm_tile_load(w, wc, k + 16 * (tid % 2) + 4*i, p.k));
        }
        for (uint j = 0; j < XRows; ++j) {
            const uint xr = min(row + r + 32 * j, p.m - 1);
            if (!load_x) continue;
            for (uint i = 0; i < 2; ++i) {
                const ulong off = k + 8 * (tid % 4) + 4 * i;
                if constexpr (is_same_v<W, MMQ8>) {
                    xv[j][i] = half4(mm_load(x + ulong(xr) * p.k, off));
                } else {
                    xv[j][i] = half4(mm_tile_load(x, xr, off, p.k));
                }
            }
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        if (load_x) {
            for (uint j = 0; j < XRows; ++j)
                for (uint i = 0; i < 2; ++i)
                    *(threadgroup half4 *)(s.tile.x + ix + j * 256 + 4 * i) = xv[j][i];
        }
        // Short tiles read each weight once. Stage vectors and transpose on
        // load there. For 32 rows two groups share each transposed weight.
        if constexpr (narrow) {
            for (uint i = 0; i < 4; ++i)
                *(threadgroup half4 *)(s.tile.w + iw + 512 * (i / 2) + 4 * (i % 2)) = wv[i];
        } else {
            for (uint i = 0; i < 16; ++i)
                s.tile.w[iw + 512 * (i / 8) + 8 * (i % 8)] = wv[i / 4][i % 4];
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        for (uint j = 0; j < 4; ++j) {
            simdgroup_half8x8 xa[A], wb[B];
            simdgroup_barrier(mem_flags::mem_none);
            for (uint b = 0; b < B; ++b)
                simdgroup_load(wb[b], s.tile.w + 64 * (8*j + c0/8 + b), 8, ulong2(0), narrow);
            simdgroup_barrier(mem_flags::mem_none);
            for (uint a = 0; a < A; ++a) simdgroup_load(xa[a], s.tile.x + 64 * (Rows/8*j + r0/8 + a), 8);
            simdgroup_barrier(mem_flags::mem_none);
            for (uint a = 0; a < A; ++a)
                for (uint b = 0; b < B; ++b)
                    simdgroup_multiply_accumulate(acc[a][b], xa[a], wb[b], acc[a][b]);
        }
    }
    // Stage partial tiles only, so a short last row never touches the next buffer.
    const bool full = p.m - row >= Rows && p.n - col >= 64;
    if (!full) threadgroup_barrier(mem_flags::mem_threadgroup);
    for (uint a = 0; a < A; ++a) {
        for (uint b = 0; b < B; ++b) {
            const uint r = r0 + 8*a, c = c0 + 8*b;
            if (full) simdgroup_store(acc[a][b], y + ulong(row + r) * p.n + col + c, p.n);
            else simdgroup_store(acc[a][b], s.out + r * 64 + c, 64);
        }
    }
    if (full) return;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    for (uint i = tid; i < Rows * 64; i += 128) {
        const uint r = row + i / 64, c = col + i % 64;
        if (r < p.m && c < p.n) y[ulong(r) * p.n + c] = s.out[i];
    }
}

#define MM_TILE(NAME, W, R) template [[host_name(NAME)]] kernel void mm_tile<W, R>( \
    const device W *, const device float *, device float *, constant MMShape &, uint2, uint, uint);
MM_TILE("mm_q8",     MMQ8,  32)
MM_TILE("mm_q8_64",  MMQ8,  64)
MM_TILE("mm_q8_24",  MMQ8,  24)
MM_TILE("mm_q8_16",  MMQ8,  16)
MM_TILE("mm_f16",    half,  32)
MM_TILE("mm_f16_64", half,  64)
MM_TILE("mm_f32",    float, 32)
#undef MM_TILE

// Use Metal's own 8x8 layout to locate the pair computed by this lane.
inline uint2 mm_position(threadgroup float *indices, uint tid, uint threads) {
    for (uint i = tid; i < 64; i += threads) indices[i] = float(i);
    threadgroup_barrier(mem_flags::mem_threadgroup);
    simdgroup_float8x8 order;
    simdgroup_load(order, indices, 8);
    const uint index = uint(order.thread_elements()[0]);
    return uint2(index / 8, index % 8);
}

// With few rows, split K across SIMD groups. Share the input fragment
// between two adjacent output tiles for the fixed-width, single-row-tile kernels.
// A block of 32 Q8_0 weights uses a single scale after its dot product.
// For the 64-wide path, dequantize both blocks before the matrix product.
// Whisper's vocabulary instead reuses each 8-column weight tile for
// up to three input tiles. The normal one-tile path keeps its reduction.
template <typename W, uint Step, uint Fixed, uint RowTiles = 1>
kernel void mm_small(const device W *w, const device float *x, device float *y,
                     constant MMShape &p, uint2 group [[threadgroup_position_in_grid]],
                     uint tid [[thread_index_in_threadgroup]], uint sg [[simdgroup_index_in_threadgroup]],
                     uint groups [[simdgroups_per_threadgroup]]) {
    const uint splits = Fixed ? Fixed : groups;
    constexpr uint ColTiles = Fixed && Step == 64 && RowTiles == 1 ? 2 : 1;
    constexpr uint Tiles = RowTiles * ColTiles;
    threadgroup float partial[Fixed ? Fixed : 32][64 * Tiles];
    const uint2 pos = mm_position(partial[0], tid, 32 * splits);
    const uint a = pos.x, b = pos.y;
    const uint col = group.x * (8 * ColTiles), row = group.y * (8 * RowTiles);
    simdgroup_float8x8 sum[Tiles];
    for (uint f = 0; f < Tiles; ++f) sum[f] = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);

    for (uint block = sg; block < p.k / Step; block += splits) {
        const ulong k = ulong(block) * Step;
        if constexpr (Step == 32) {
            const device float *x0 = x + ulong(min(row + b, p.m - 1)) * p.k;
            const device float *x1 = x + ulong(min(row + b + 1, p.m - 1)) * p.k;
            const device MMQ8 &q = w[ulong(min(col + a, p.n - 1)) * (p.k / 32) + block];
            simdgroup_float8x8 dot = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);
            for (uint j = 0; j < 8; j += 4) {
                const half4 wv = half4(mm_quants(q.q + 4*b + j));
                const ulong v = k + 8 * (a / 2) + 2 * (a % 2) + j;
                const float2 p0 = float2(*(const device packed_float2 *)(x0 + v));
                const float2 p1 = float2(*(const device packed_float2 *)(x1 + v));
                for (uint i = 0; i < 2; ++i) {
                    simdgroup_half8x8 wa;
                    simdgroup_float8x8 xb;
                    wa.thread_elements()[0] = wv[i];
                    wa.thread_elements()[1] = wv[i + 2];
                    xb.thread_elements()[0] = p0[i];
                    xb.thread_elements()[1] = p1[i];
                    simdgroup_multiply_accumulate(dot, wa, xb, dot);
                }
            }
            for (uint i = 0; i < 2; ++i)
                sum[0].thread_elements()[i] = fma(float(q.d), dot.thread_elements()[i], sum[0].thread_elements()[i]);
        } else {
            for (uint j = 0; j < 8; j += 4) {
                const ulong v = k + 8 * a + j;
                float4 p0[RowTiles], p1[RowTiles];
                for (uint r = 0; r < RowTiles; ++r) {
                    const ulong t = min(row + 8*r + b, p.m - 1);
                    p0[r] = mm_load(x, t * p.k + v);
                    p1[r] = mm_load(x, min(t + 1, ulong(p.m - 1)) * p.k + v);
                }
                for (uint f = 0; f < ColTiles; ++f) {
                    const ulong base = ulong(min(col + 8*f + a, p.n - 1)) * p.k;
                    float4 w0, w1;
                    if constexpr (is_same_v<W, MMQ8>) {
                        // Each lane's two fragments share one block and scale.
                        const device MMQ8 &q = w[base / 32 + 2 * block + b / 4];
                        const device char *src = q.q + 8 * (b % 4) + j;
                        w0 = float4(mm_quants(src)) * float(q.d);
                        w1 = float4(mm_quants(src + 8)) * float(q.d);
                    } else {
                        const ulong u = base + k + 8 * b + j;
                        w0 = mm_load(w, u);
                        w1 = mm_load(w, u + 8);
                    }
                    for (uint i = 0; i < 4; ++i) {
                        simdgroup_float8x8 wa, xb;
                        wa.thread_elements()[0] = w0[i];
                        wa.thread_elements()[1] = w1[i];
                        for (uint r = 0; r < RowTiles; ++r) {
                            xb.thread_elements()[0] = p0[r][i];
                            xb.thread_elements()[1] = p1[r][i];
                            simdgroup_multiply_accumulate(sum[f * RowTiles + r], wa, xb, sum[f * RowTiles + r]);
                        }
                    }
                }
            }
        }
    }
    threadgroup_barrier(mem_flags::mem_threadgroup);
    for (uint f = 0; f < Tiles; ++f) simdgroup_store(sum[f], partial[sg] + 64*f, 8);
    threadgroup_barrier(mem_flags::mem_threadgroup);
    for (uint i = tid; i < 64 * Tiles; i += 32 * splits) {
        const uint r = row + 8 * ((i / 64) % RowTiles) + i % 8;
        const uint c = col + 8 * (i / (64 * RowTiles)) + i / 8 % 8;
        if (r >= p.m || c >= p.n) continue;
        float v = 0;
        for (uint s = 0; s < splits; ++s) v += partial[s][i];
        y[ulong(r) * p.n + c] = v;
    }
}
#define MM_SMALL(NAME, W, S, F) template [[host_name(NAME)]] kernel void mm_small<W, S, F>( \
    const device W *, const device float *, device float *, constant MMShape &, uint2, uint, uint, uint);
MM_SMALL("small_q8_block",    MMQ8,  32, 0)
MM_SMALL("small_q8",          MMQ8,  64, 0)
MM_SMALL("small_q8_block_16", MMQ8,  32, 16)
MM_SMALL("small_q8_16",       MMQ8,  64, 16)
MM_SMALL("small_f16",         half,  64, 0)
MM_SMALL("small_f16_8",       half,  64, 8)
MM_SMALL("small_f32",         float, 64, 0)
#undef MM_SMALL
template [[host_name("wh_vocab_f16")]] kernel void mm_small<half, 64, 2, 3>(
    const device half *, const device float *, device float *, constant MMShape &, uint2, uint, uint, uint);

// Pack each group of eight rows for the 16 x 16 Q8_0 kernel. The same
// input can feed multiple projections. Token verification keeps its floats.
struct MMInput { half2 v[4]; };
kernel void mm_pack(const device float *x, device MMInput *packed, constant MMShape &p,
                    uint tid [[thread_index_in_threadgroup]], uint id [[thread_position_in_grid]]) {
    threadgroup float indices[64];
    const uint2 pos = mm_position(indices, tid, 128);
    const uint row = id / p.k * 8, k = id % p.k / 32 * 32 + pos.x;
    if (row >= p.m) return;
    MMInput v;
    for (uint h = 0; h < 2; ++h) {
        const device float *in = x + ulong(min(row + pos.y + h, p.m - 1)) * p.k + k;
        for (uint j = 0; j < 4; ++j) v.v[j][h] = half(in[j*8]);
    }
    packed[id] = v;
}

[[max_total_threads_per_threadgroup(32)]]
kernel void mm_packed_q8(const device MMQ8 *w, const device MMInput *x, device float *y,
                         constant MMShape &p, uint2 group [[threadgroup_position_in_grid]],
                         uint lane [[thread_index_in_simdgroup]]) {
    threadgroup float indices[64];
    const uint2 pos = mm_position(indices, lane, 32);
    const uint a = pos.x, b = pos.y, stride = p.k / 32;
    const uint row = 16 * group.x, col = 16 * group.y;
    simdgroup_float8x8 acc[2][2];
    for (uint r = 0; r < 2; ++r)
        for (uint c = 0; c < 2; ++c)
            acc[r][c] = make_filled_simdgroup_matrix<float, 8, 8>(0.0f);

    for (uint k = 0; k < stride; ++k) {
        MMInput inputs[2];
        for (uint r = 0; r < 2; ++r) {
            const uint tile = min(row/8 + r, (p.m - 1)/8);
            inputs[r] = x[tile * p.k + k*32 + lane];
        }
        for (uint c = 0; c < 2; ++c) {
            const device MMQ8 &block = w[(col + c*8 + a) * stride + k];
            for (uint j = 0; j < 4; ++j) {
                const half2 v = half2(as_type<char2>(*(const device ushort *)(block.q + j*8 + b))) * block.d;
                simdgroup_half8x8 weights;
                weights.thread_elements()[0] = v.x;
                weights.thread_elements()[1] = v.y;
                for (uint r = 0; r < 2; ++r) {
                    simdgroup_half8x8 data;
                    data.thread_elements()[0] = inputs[r].v[j].x;
                    data.thread_elements()[1] = inputs[r].v[j].y;
                    simdgroup_multiply_accumulate(acc[r][c], weights, data, acc[r][c]);
                }
            }
        }
    }
    for (uint r = 0; r < 2; ++r) {
        for (uint h = 0; h < 2; ++h) {
            const uint m = row + r*8 + b + h;
            if (m < p.m)
                for (uint c = 0; c < 2; ++c)
                    y[ulong(m) * p.n + col + c*8 + a] = acc[r][c].thread_elements()[h];
        }
    }
}
