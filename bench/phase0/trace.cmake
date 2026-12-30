# Compile observers into a separate library, always editing a build-directory copy.
function(observe target relative)
    set(src "${CMAKE_SOURCE_DIR}/${relative}")
    get_filename_component(dir "${src}" DIRECTORY)
    get_filename_component(name "${src}" NAME)
    set(copy "${CMAKE_BINARY_DIR}/observed_${name}")
    file(READ "${src}" observed)
    math(EXPR last "${ARGC} - 1")
    foreach(i RANGE 2 ${last} 2)
        math(EXPR j "${i} + 1")
        set(anchor "${ARGV${i}}")
        string(FIND "${observed}" "${anchor}" at)
        if(at EQUAL -1)
            message(FATAL_ERROR "Unrecognized ${relative} at ${anchor}")
        endif()
        string(REPLACE "${anchor}" "${ARGV${j}}\n${anchor}" observed "${observed}")
    endforeach()
    file(WRITE "${copy}" "${observed}")
    set_source_files_properties("${src}" TARGET_DIRECTORY ${target} PROPERTIES HEADER_FILE_ONLY TRUE)
    set_source_files_properties("${copy}" TARGET_DIRECTORY ${target} PROPERTIES INCLUDE_DIRECTORIES "${dir}")
    target_sources(${target} PRIVATE "${copy}")
endfunction()

function(phase0_trace)
    # The public Qwen result exposes text but no generated IDs.
    observe(transcribe src/arch/qwen3_asr/model.cpp
        "// Strip trailing EOS if present (match the reference transcript)." [=[
        for (auto id : prompt_ids) transcribe::log_msg(TRANSCRIBE_LOG_LEVEL_INFO, "phase0.prompt %d", id);
        for (auto id : generated_ids) transcribe::log_msg(TRANSCRIBE_LOG_LEVEL_INFO, "phase0.token %d", id);
    ]=]
        "next_tok = argmax_tok;" [=[
        if (dumps_on) {
            char key[40];
            std::snprintf(key, sizeof(key), "dec.step.%zu", generated_ids.size());
            transcribe::debug::dump_tensor(key, ggml_graph_get_tensor(sb.graph, "step.logits"), "dec.step");
        }
    ]=])
    # The buffered encoder already prefixes dumps by chunk. Capture the
    # predictor on both sides of each call, before the committed state moves.
    observe(transcribe src/arch/parakeet/decoder.cpp
        "state_io      = std::move(state);" [=[
        if (transcribe::debug::enabled()) {
            const long long shape[] = {n_layers, 2, H};
            auto dump = [&](const char *name, const LstmState &s) {
                std::vector<float> hc;
                for (int l = 0; l < n_layers; ++l) {
                    hc.insert(hc.end(), s.h[l].begin(), s.h[l].end());
                    hc.insert(hc.end(), s.c[l].begin(), s.c[l].end());
                }
                transcribe::debug::dump_host_f32(name, hc.data(), hc.size(), shape, 3, "rnnt.carry");
            };
            dump("state.in", state_io);
            dump("state.out", state);
            log_msg(TRANSCRIBE_LOG_LEVEL_INFO, "m1.chunk %d %d %d %d %zu",
                    frame_offset, T_enc_new, last_token_io, last_token, out_tokens.size());
        }
    ]=])
    # Observe each compute buffer once. Synchronization can revisit old buffers.
    observe(ggml-metal ggml/src/ggml-metal/ggml-metal-context.m
        "[cmd_buf enqueue];" [=[
        if (getenv("PHASE0_METAL")) {
            [cmd_buf addCompletedHandler:^(id<MTLCommandBuffer> done) {
                GGML_LOG_INFO("gpu_interval %.9f %.9f\n", done.GPUStartTime, done.GPUEndTime);
            }];
        }
    ]=])
endfunction()
cmake_language(DEFER CALL phase0_trace)
