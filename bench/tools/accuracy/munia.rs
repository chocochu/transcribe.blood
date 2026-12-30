//! Optional reference probe for Koelony Munia. The decision logic, feature
//! extraction and embedded classifier all come from the pinned upstream files.
#![allow(dead_code, unused_imports)]

mod stt {
    pub mod hallucination;
    pub mod mvad;
    pub mod silence;
    pub mod transcript;
    pub mod vocabulary;
}

use std::io::{self, BufRead, Read, Write};
use stt::{mvad, silence, transcript};

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    while !input.fill_buf()?.is_empty() {
        let mut header = [0; 8];
        input.read_exact(&mut header)?;
        let samples = u32::from_le_bytes(header[..4].try_into().unwrap());
        let bytes = u32::from_le_bytes(header[4..].try_into().unwrap());
        let mut floats = vec![0; samples as usize * 4];
        input.read_exact(&mut floats)?;
        let pcm: Vec<u8> = floats
            .as_chunks::<4>()
            .0
            .iter()
            .flat_map(|s| {
                let sample = f32::from_le_bytes(*s) * 32768.0;
                (sample.round_ties_even() as i16).to_le_bytes()
            })
            .collect();
        let mut text = vec![0; bytes as usize];
        input.read_exact(&mut text)?;
        let text = String::from_utf8(text).unwrap();

        let mac = silence::SpeechProfile::MacOs;
        let activity = silence::VoiceActivity::measure_with_profile(&pcm, 16000, mac);
        let energy = activity.has_speech_with_profile(mac);
        // Run the classifier on every file to isolate the volume check.
        let detected = mvad::evaluate_pcm_le(&pcm, 16000).unwrap().has_speech;
        // Score the Qwen text body only. The library has already removed any language tag.
        let clean = transcript::normalize_transcript(&transcript::collapse_repetitions(
            &text,
            transcript::QWEN3_ASR_REPETITION_THRESHOLD,
        ));
        let accepted = silence::accept_transcript("qwen", &activity, Some(clean)).is_some();
        writeln!(
            output,
            "{}",
            serde_json::json!({
                "voiced_ms": activity.voiced_ms,
                "energy": energy, "mvad": detected, "accepted": accepted,
            })
        )?;
        output.flush()?;
    }
    Ok(())
}
