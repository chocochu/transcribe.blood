# Whisper exposes no token rows. Observe each candidate tier on a scratch
# copy only. The final tier is chosen unless the no-speech gate discards it.
if(TRANSCRIBE_METAL)
    # Reuse the existing PHASE0_METAL completion observer for --gpu.
    include("${CMAKE_CURRENT_LIST_DIR}/../../../shared/trace.cmake")
endif()

function(whisper_probe)
    set(dir "${CMAKE_SOURCE_DIR}/src/arch/whisper")
    set(copy "${CMAKE_BINARY_DIR}/whisper-probe.cpp")
    file(READ "${dir}/model.cpp" source)
    set(anchor "const float tier_comp_ratio  = compute_compression_ratio_hf(comp_tail, vocab_size);")
    string(FIND "${source}" "${anchor}" pos)
    if(pos EQUAL -1)
        message(FATAL_ERROR "Expected transcribe.cpp v0.6.0")
    endif()
    set(probe [=[
        if (const char *path = std::getenv("WHISPERREF_TOKENS")) {
            std::ofstream out(path, std::ios::app);
            out << time_offset_ms << ' ' << ti;
            for (auto id : prompt_ids) out << ' ' << id;
            out << " |";
            for (auto id : comp_tail) out << ' ' << id;
            out << '\n';
        }
    ]=])
    string(REPLACE "${anchor}" "${probe}\n${anchor}" source "${source}")
    string(REPLACE "if (step == 19) {" [=[
        if (step == 0) tier_try_dump("dec.logits_raw.gen1", step_db.out, "decoder.logits_raw.gen1");
        if (step == 19) {
    ]=] source "${source}")
    file(WRITE "${copy}" "${source}")
    set_source_files_properties("${dir}/model.cpp" TARGET_DIRECTORY transcribe PROPERTIES HEADER_FILE_ONLY TRUE)
    set_source_files_properties("${copy}" TARGET_DIRECTORY transcribe PROPERTIES INCLUDE_DIRECTORIES "${dir}")
    target_sources(transcribe PRIVATE "${copy}")
endfunction()
cmake_language(DEFER CALL whisper_probe)
