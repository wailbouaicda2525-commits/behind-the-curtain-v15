# Kommunalka reference-style pilot — revised two-minute preview

## Why this version exists

The previous preview was rejected because **the same five photographs returned across eighteen anchor runs**. This revision fixes the cause rather than re-cropping the same images: **fifteen different photographs, each appearing exactly once**, plus **five original explanatory graphics**. The renderer now refuses to build if a photograph repeats, if two anchors contain identical file bytes, or if the counts differ from 15 + 5.

## Deliverable

- **File:** `NAPOLEON_Reference_Style_Pilot_2min_1080p.mp4`
- **Measured runtime:** **120.000 seconds / 02:00.000**
- **Picture:** 1920×1080, 24 fps, H.264.
- **Sound:** stereo AAC, 48 kHz.
- **Size:** 36,277,857 bytes.
- **SHA-256:** `f2e9fa6f63c9b8eb58aa5e2789f3646e6e0c5308d39702bb6387293725021f6e`
- **Status:** preview only; **not published, not scheduled, not added to release history**.

## Narration and timing

- **20 phrases / 246 words**, unchanged from the approved script.
- Narration text is locked by SHA-256 `ff8ccbca4a08686eb2d1a319df80c294228cf6b3030ddf498ab680cf142ba9c0`; the build fails if the words change.
- Micro-edit duration: minimum **4.029 s**, median **6.049 s**, maximum **8.196 s** — so the earlier "3–7 second" wording is superseded by these measured values.
- Audio, captions and micro-edits share one measured timeline; exact runtime is enforced by 48 kHz PCM.

## Visual plan

| Passage | Image | Honest status |
|---|---|---|
| 1 | Dovlatov museum communal corridor | modern museum documentation |
| 2 | Dovlatov's room | modern museum documentation |
| 3 | Cat at a communal-flat window, 2015 | modern interior |
| 4 | 4th Syromyatnichesky communal house stairs, 2005 | communal house/dormitory, **not** a kommunalka |
| 5 | Salamatinykh manor, Medyn, 2014 | kommunalka building exterior |
| 6 | MSU dormitory students, probably 1964 | **dormitory**, not a kommunalka |
| 7 | Hammond in his MSU dormitory room, 1964 | **dormitory**, not a kommunalka |
| 8 | Musa Dzhalil museum apartment corridor | museum reconstruction |
| 9 | Dorogomilovo housing, Moscow, 1958 | housing context |
| 10 | Leninsky Prospect, Moscow, 1958 | housing context |
| 11 | Soviet Central Asia housing, 1964 | housing context, location unidentified |
| 12 | Vilnius museum 1960s flat reconstruction | museum reconstruction, not a kommunalka |
| 13 | New Arbat from the Ukraina Hotel, 1972 | housing context |
| 14 | Kiev construction zone, 1975 | housing context |
| 15 | Worker's family in a standard Kiev flat, 1976 | **separate flat**, not a kommunalka |

The five non-photographic passages are original graphics: proposed room allocation, eight equal shares, five family cells around one kitchen, communal-versus-separate comparison, and the era timeline. Full credits and licences are in `SOURCES.md`.

No Colgate project media, no agency photography, no tourism or disaster filler, no unlicensed editorial images, and no source film are used.

## Actual five-second review

All **24 decoded frames** (`00:00`–`01:55`) were inspected in `QA_contact_sheet_01.jpg` and `QA_contact_sheet_02.jpg`:

- No blank or missing frame, no promotional interstitial, no clipped headline.
- The formerly repeated cat image now appears once; the second cat view was replaced by the documented museum corridor, which reads clearly as shared living space.
- Audio remains **−15.6 LUFS integrated**, **3.7 LU** range, **−6.2 dBFS** true peak.
- `QA_contact_sheet_01.jpg` was re-checked after the replacement; `QA_contact_sheet_02.jpg` is unchanged in content from the previous pass and still shows no defect.

## Long-form work delivered earlier

Duration-first planning, chapter budgets, ±6% narration conformance, frame-accurate muxing and pool-scaling safeguards remain in the production path, covered by **30 passing tests**. These are scaling and integration tests; no complete 10–60-minute episode has been rendered.

**Publication remains a separate decision after you watch this exact MP4.**
