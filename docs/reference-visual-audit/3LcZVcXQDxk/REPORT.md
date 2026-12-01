# Warnoctis reference — editorial analysis from 261 real captures

## Scope and evidence

- **Reference:** [They Were Told to Expect Gangsters. Then the Americans Arrived (Germany 1945)](https://www.youtube.com/watch?v=3LcZVcXQDxk), Warnoctis.
- **Probed duration:** 1303.336 seconds (21:43.336).
- **Visual audit:** **261 real source frames**, decoded independently at exact timestamps `00:00, 00:05, … 21:40`; no scene-based cherry-picking, no AI reconstruction, no substitute thumbnail analysis.
- **Successful source route:** the original progressive H.264/AAC stream, **640×360 at 30 fps**. The frames were not upscaled from a smaller storyboard. Fine typography measurements are therefore approximate, but composition, editorial treatment and sequencing are clearly reviewable.
- **Review material:** [`frames/`](frames/) and **17 chronological sheets** in [`contact_sheets/`](contact_sheets/). Sheet 1 covers 00:00–01:15; sheet 17 covers 21:20–21:40.
- **Narration audit:** [`narration_alignment.json`](narration_alignment.json) aligns each five-second image with the words spoken inside that same interval. The cleaned transcript is [`reference_transcript.txt`](reference_transcript.txt). Captions are YouTube auto-captions and can contain transcription errors.
- **Objective measurements:** [`audit_metrics.json`](audit_metrics.json) and [`audio_metrics.json`](audio_metrics.json).

All 17 sheets were visually reviewed for this report. This is an editorial analysis of the **reference**, not a claim that the uploaded NAPOLEON episode has been freshly decoded and compared frame-for-frame. The NAPOLEON comparison below is explicitly against its production rules and recorded build metadata.

## Executive conclusion

The reference is **not a slideshow that replaces an image every 10–15 seconds**. It is a controlled archival editorial system built from two nested layers:

1. **A small number of visual anchors** — an archival photograph, a map, a document or a short source-film excerpt — which can remain for 15–60 seconds.
2. **Frequent information-bearing micro-edits** on that anchor — reframing, slow movement, arrows, a number, a key phrase, a quotation, a checklist tick, a label or a bilingual phrase — usually visible from one five-second sample to the next.

The important unit is therefore **not “new layout every beat.”** It is **new meaning while the visual anchor remains coherent**. This is the largest conceptual difference from the current NAPOLEON direction.

The reference also uses **16 chapters in 21:43**, averaging **81.5 seconds**, while the current NAPOLEON script rule asks for **345–405 words and roughly 2.3–2.6 minutes per chapter**. Its published source notes explicitly describe **4–6 second film excerpts comprising about 7% of the video**, whereas NAPOLEON was configured for **15-second film plates and a 30% beat target**.

In short: the previous technical QA proved resolution, duration and synchronisation flags; it did **not** prove editorial similarity to this reference.

## Measured structure and pacing

### Chapters

| Start | Length | Chapter | Dominant editorial treatment observed |
|---|---:|---|---|
| 00:00 | 98 s | Roetgen, 12 September 1944 | Place title, map, 4–6 s film, arrows, faces, key phrases, film agenda, short subscribe CTA |
| 01:38 | 56 s | What they had been told | Propaganda cartoon, progressive checklist, Ruhr map, quotation card, “THE WORST” |
| 02:34 | 105 s | Aachen | Location map, street film, ruins, “A WHITE FLAG”, “THE FIRST CITY”, 800, coffee |
| 04:19 | 57 s | The interrogators | Orders checklist, sustained portrait reframing, red **5**, “A POLITICAL MISTAKE”, quotation |
| 05:16 | 88 s | The mayor of Aachen | Oppenhoff checklist, map-based Operation Carnival explanation, “A LONG ARM” |
| 06:44 | 103 s | White sheets | Movement arrows, window checklist, Himmler quotation, Brettheim map and sentence checklist |
| 08:27 | 65 s | A city that surrendered | Heidelberg map, tower and notices, Marie Baum context, document quotation, city view |
| 09:32 | 68 s | Do you have chocolate? | Children, jeep motif, bilingual quotation, Black soldier context, letter-home label |
| 10:40 | 75 s | The rule against smiling | “FORBIDDEN”, non-fraternisation checklist, smile quotation, “IT DID NOT WORK” |
| 11:55 | 71 s | What they were made to see | Camps checklist, Buchenwald/Weimar map, **+1,000**, “WE DID NOT KNOW” |
| 13:06 | 71 s | One hundred and thirty-one questions | Fragebogen document, **131**, question checklist, **>40%**, “PERSIL CERTIFICATES” |
| 14:17 | 72 s | Cigarettes and jazz | Currency typography, cigarette brands, exchange checklist, basketball, Red Army map |
| 15:29 | 96 s | Running toward the Americans | Elbe meeting, Tangermünde map, “NOT TO THE RUSSIANS”, “THE SAFEST PLACE” |
| 17:05 | 86 s | The fields by the Rhine | 19-camp map, prisoner totals, **99,055**, hunger/cold/humiliation, disputed-deaths checklist |
| 18:31 | 85 s | The day the Americans left | Soviet-zone map, July withdrawal checklist, Zeiss works, **45 YEARS** |
| 19:56 | 107.3 s | What they remembered | Earlier motifs return, Airlift, Allies, closing quotation, “NOT FRIENDSHIP. NOT YET.”, comments/end |

- **Chapter count:** 16.
- **Mean chapter length:** 81.5 seconds.
- **Median:** 80 seconds.
- **Range:** 56–107.3 seconds.
- At this density, a 17:09 film would naturally have approximately **12–13 chapters**, not seven.

### Narration and mix

- **3,701 spoken-word tokens** after rolling-caption de-duplication and removal of `[music]` events.
- **Approximately 171 words/minute** across the captioned narration span.
- **Median 14 words per five-second window**; only one five-second window has no captioned speech.
- Published narration-plus-music mix: **−15.7 LUFS integrated**, **3.1 LU loudness range**, **−2.3 dBFS true peak**.

The loudness figures describe the published stereo mix, not isolated narration and music stems. The controlled 3.1 LU range is consistent with a restrained, narration-first master rather than large cinematic loudness swings.

## The reference's actual visual grammar

### 1. The anchor can remain; the information must advance

Examples visible in the sheets:

- **00:20 and 00:50:** the crowd photograph returns, but its editorial role changes with arrows and new narration.
- **00:55–01:05:** the civilians remain while **AFRAID** and then **NOT WHAT THEY EXPECTED** add the emotional argument.
- **04:40–05:05:** one young man's portrait is held through several reframings; the red **5** and **A POLITICAL MISTAKE** turn it into evidence rather than a static filler image.
- **13:20–14:05:** the Heidelberg tower remains the chapter anchor while **131**, a Fragebogen checklist, **>40%** and **PERSIL CERTIFICATES** advance separate facts.
- **19:25–19:55:** one street image supports withdrawal, people taken, Zeiss works, families left behind and **45 YEARS** through changing text and framing.

This is intentional motif reuse. A uniqueness penalty that forces a new asset merely because 10–15 seconds elapsed would work against the reference style. Repetition is weak only when **no new information or visual treatment** arrives.

### 2. Five restrained treatments dominate

The video does not depend on a large catalogue of unrelated layouts:

1. **Full archival image**, normally with blurred duplicate imagery filling side areas when required.
2. **One inset archival plate** on a dark, tactile paper-like field, especially for portrait photographs.
3. **Full explanatory map**, pale and desaturated, with labels, routes, regions and arrows animated over time.
4. **Document / quotation / checklist card**, cream paper with a small crimson header or quotation mark.
5. **Chapter card**, dimmed archival background, bold off-white title, small red chapter label and restrained date line.

Split screens and wipes occur, but they are transitions within this system, not the main creative idea.

### 3. Large typography carries only the argument

Small white subtitles remain at the bottom, usually one or two lines. The large central typography appears only when it adds a memorable fact or contrast:

- **00:25 — FIVE YEARS**
- **01:00 — AFRAID**
- **03:15 — A WHITE FLAG**
- **03:35 — 800 / MEN LEFT**
- **05:00 — 5 / OF 30 CONDEMNED IT ON MORAL GROUNDS**
- **10:00–10:05 — “Hast du Schokolade?” / “Do you have chocolate?”**
- **11:15 — IT DID NOT WORK**
- **12:30 — +1,000**
- **13:25 — 131 QUESTIONS**
- **13:45 — >40%**
- **14:30 — CURRENCY: CIGARETTES**
- **17:45 — 99,055**
- **19:45 — 45 YEARS**
- **21:15 — NOT FRIENDSHIP. NOT YET.**

Most overlays are off-white; muted yellow marks emphasis; red is used selectively. The central phrase is not a second full subtitle track and is not constant decoration.

### 4. Maps and documents do explanatory work

Maps are held long enough to explain geography rather than flashed as decoration. Notable sequences include 02:05–02:15, 05:55–06:20, 06:50–07:05, 07:35–07:50, 08:35–08:50, 12:20–12:30, 15:40–16:00, 16:20–16:35, 17:30–17:40 and 18:40–18:50.

Checklists progressively tick items at, among other places, 01:50–01:55, 05:35–05:45, 06:05–06:15, 08:00–08:10, 10:50–10:55, 18:05–18:20 and 19:10–19:15. Quotations are visibly marked as quotations or paraphrases and tied to a speaker/date where appropriate.

### 5. Restrained colour and motion

Across the 261 samples:

- **Median mean luminance:** 77.2/255.
- **Median RGB channel-range measure:** 19.2/255, consistent with restrained saturation and warm monochrome treatment.
- **88.1%** of adjacent five-second samples have a normalized mean pixel difference greater than 0.03; **81.5%** exceed 0.05.

The last two figures are **not a shot-cut count**. They measure visible change between samples, including zoom, crop, animation and overlays. Together with the sheets, they confirm that “same base photograph” does not mean a frozen slideshow. Motion is mostly slow push/pan, reframing, dissolves and informational animation rather than conspicuous 3D or whip transitions.

### 6. Archive film is punctuation, not a quota

The creator's own source description states that film clips are **short 4–6 second excerpts, re-graded and reframed, about 7% of the video**. The sampled frames support that secondary role. Photographs, maps, documents and cards carry most of the narrative.

More archival video should therefore mean **more precisely matched short excerpts**, not 15-second looping plates inserted until a 30% target is reached.

### 7. Promotion does not break the documentary in half

The reference places a compact subscribe sequence around **01:20–01:35**, after the opening human hook, and closes with comments plus a related-film prompt. There is no mid-documentary two-book commercial in the observed reference. NAPOLEON's chapter-two and penultimate banners, separate midroll book film and closing book narration are a structural departure, not a cosmetic difference.

## Code-level comparison with current NAPOLEON production

| Area | Current NAPOLEON rule / recorded build | Reference evidence | Required conceptual correction |
|---|---|---|---|
| Chapter architecture | 345–405 words; about 2.3–2.6 minutes | 56–107 seconds; mean 81.5 seconds | Build shorter, scene-led chapters around one human/event turn |
| First episode | 7 chapters in 17:09 | Reference density implies about 12–13 at that runtime | Increase meaningful chapter turns, not arbitrary chapter cards |
| Visual timing | Replace/schedule beats normally every 10–15 seconds | Anchor can hold 15–60 seconds while information changes between 5-second samples | Separate **anchor duration** from **micro-edit timing** |
| Archive film | 30% of beats; normalized 15-second plates | Creator declares 4–6 second excerpts, about 7% runtime | Use short exact excerpts; do not force a 30% quota |
| Asset reuse | Repetition penalty encourages fresh media | Motifs deliberately return with new facts and framing | Penalize information-free repetition, not meaningful motif reuse |
| Layout philosophy | Multiple semantic layouts rotate by beat | A restrained five-treatment system with progressive overlays | Stop treating layout count as premium quality |
| Maps | Available as a layout | Multi-step geographic explanations with arrows, zones, labels and checklists | Animate the actual narration's spatial argument |
| Typography | Caption cues plus editorial scene treatments | Small subtitles plus selective factual keywords/numbers/cards | Add meaning, not more permanent text |
| Promotion | Two banners, a midroll book interstitial and closing book narration | Short subscribe sequence and related-film ending; no book midroll observed | Remove the midroll from a reference-matching cut |
| QA | Duration, resolution, flags and synchronisation checks passed | Editorial structure is the quality differentiator | Add five-second editorial contact-sheet review and reference-specific gates |

## Reference-matching production specification

These are the rules indicated by the evidence. **No production file or scheduled video was changed by this audit.**

1. **Chapter length:** normally **60–105 seconds**, with one concrete event, person, document or contradiction per chapter. At roughly 171 words/minute, this is usually around **180–290 spoken words**, not a fixed 345–405.
2. **Two timing layers:** a visual anchor normally lasts **15–45 seconds** and may remain longer; a meaningful micro-edit should normally arrive every **3–7 seconds**. Do not replace a good archival anchor merely to satisfy a timer.
3. **Micro-edit vocabulary:** slow crop/push, arrow, map route, location label, key phrase, statistic, quotation, bilingual phrase, checklist tick, document detail or a 4–6 second source-film insert.
4. **Archive film:** target roughly **5–10% of runtime** for this exact style, using precise 4–6 second excerpts. Never pad or loop unrelated film to satisfy a ratio. More clips can be used when their evidentiary match is strong.
5. **Photographs:** permit deliberate motif reuse across a chapter, but every return needs a new crop, label, fact, overlay or narrative role.
6. **Maps/documents:** use them whenever the narration contains movement, geography, policy, chronology or documentary evidence. Build the explanation progressively instead of displaying one static card.
7. **Typography:** retain small bottom subtitles; use large text only for the fact or contradiction the narration just introduced. Off-white first, muted yellow second, red selectively.
8. **Grade:** unified warm monochrome/desaturated archival treatment, dark vignette and tactile backgrounds; preserve faces and document legibility.
9. **Promotion:** no separate midroll book commercial in the reference-matching format. Keep promotion outside the narrative or use the description/end context.
10. **Editorial QA before scheduling:** decode a capture every five seconds, generate contact sheets and narration alignment, review every sheet, and fail on irrelevant media, information-free repetition, illegible cards, decorative maps, long archive-film padding or a midroll that breaks the story.

## Bottom line

The reference's quality comes from **narration-to-information editing**, not from calling a render “Premium,” adding more layouts, or increasing the quantity of moving footage. The next implementation should preserve a coherent archival anchor while making the **facts visible as the sentence unfolds**.
