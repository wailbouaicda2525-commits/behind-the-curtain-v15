# Kommunalka reference-style pilot — exact two-minute delivery review

## Deliverable

- **File:** `NAPOLEON_Reference_Style_Pilot_2min_1080p.mp4`
- **Measured runtime:** **120.000 seconds / 02:00.000**
- **Picture:** 1920×1080, 24 fps, H.264.
- **Sound:** stereo AAC, 48 kHz.
- **Status:** preview only; **not uploaded, not scheduled, not added to release history**.
- **SHA-256:** `794d65053997dc8a575ea63c799d83d35c3148e81706259c1db1a2b05b9c33f7`
- The earlier 03:01.708 preview and its third contact sheet were removed to avoid confusing the two versions.

## Exact-runtime method

The replacement was written as a shorter, complete script; the old video was not cut off mid-story.

- Raw measured narration timeline: **114.000 seconds**.
- Pitch-preserving tempo ratio: **0.95**, within the permitted ±6% range.
- Conformed timeline before final PCM padding: **119.976542 seconds**.
- Exact 48 kHz PCM timeline and final MP4: **120.000 seconds**.
- Audio, captions and visual timings use the same measured scale factor.

## Structure measured from the rendered timeline

| Start | Section |
|---|---|
| 00:00 | Opening hook — one front door, several families |
| 00:27.700 | Chapter 1 — The Room and the Corridor |
| 01:07.890 | Chapter 2 — The Promise of a Separate Flat |
| 02:00.000 | End |

- **246 words in 20 narration-linked micro-edits**.
- Micro-edit duration: median **6.049 seconds**, mean **6.000 seconds**, range **4.029–8.196 seconds**.
- **18 consecutive visual-anchor runs**.
- Approximately **124.52 words/minute** across the captioned speech span, still slower than the reference; exact pacing parity is not claimed.
- **No book banner, no midroll, no closing advertisement.**
- No unrelated source-film quota. No exact communal-apartment film was licence-verified, so this pilot uses 0% source film.

## Actual five-second review

All **24 decoded frames** from `00:00` through `01:55` were inspected in two contact sheets:

- `QA_contact_sheet_01.jpg` — samples 1–16, 00:00–01:15.
- `QA_contact_sheet_02.jpg` — samples 17–24, 01:20–01:55.

No blank frame, missing picture, unintended promotional interstitial or obvious clipped headline was detected. Modern museum photographs remain labelled as modern museum views; explanatory graphics remain labelled as original graphics.

## Audio

Published-mix measurements: **−15.6 LUFS integrated**, **3.7 LU loudness range**, **−6.2 dBFS true peak**. These describe narration plus music, not isolated stems.

## Long-form scaling correction delivered with this pilot

The production entry point now plans runtime before rendering:

- 10–60 minute target, exact frame allocation and 60–105 second chapters.
- Spoken-word minimum/target/maximum supplied to every chapter writer.
- One explicit rewrite attempt when an LLM chapter misses its word budget; invalid scripts fail before narration.
- Measured narration conformance limited to ±6%; larger mismatches block rendering instead of over-speeding the narrator.
- Word timestamps scale with the conformed audio.
- No separate book midroll or mid-chapter promotional banner.
- Actual muxed master duration is probed with FFprobe; an error over 0.25 seconds blocks publication.
- Sourced-image requirements scale with chapter count instead of stretching a tiny pool across a long episode.

**30 automated tests pass**, including exact budget tests for **10:00, 17:09, 30:00 and 60:00**, real FFmpeg audio-conformance measurement, and a production-chapter test proving that words and audio scale together. These are scaling/unit/integration tests, not a claim that a new 60-minute episode has already been rendered or published.

**Publication remains a separate user decision after watching this exact two-minute MP4.**
