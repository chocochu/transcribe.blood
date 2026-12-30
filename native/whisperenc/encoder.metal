// Collect the three taps for each input channel in GGUF's [out, in, tap]
// weight order. Only the first convolution reads a potentially short window.
kernel void whisper_im2col(const device float *x, device float *patch, constant uint *p,
                           uint2 i [[thread_position_in_grid]]) {
    const uint channels = p[0], frames = p[1], stride = p[2];
    if (i.x >= channels) return;
    for (uint tap = 0; tap < 3; ++tap) {
        const uint t = i.y * stride + tap - 1;
        patch[(i.y * channels + i.x) * 3 + tap] = t < frames ? x[t * channels + i.x] : 0;
    }
}
