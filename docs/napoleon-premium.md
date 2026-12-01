# NAPOLEON PREMIUM — narration-led editorial documentary

## What changed

NAPOLEON long-form no longer rotates a handful of pictures on a fixed timer. A
**Visual Director** reads the actual word timestamps, builds sentence-safe visual
beats (normally **10–15 seconds**), and gives each beat its own:

- narration excerpt, named entities, dates, figures and visual concepts;
- Wikimedia Commons search queries;
- sourced photo or source-film asset, with provenance and license metadata;
- semantic layout: `archive`, `portrait`, `document`, `editorial`, `map`, `split`, or `data`;
- existing-archive fallback when no suitable new source is found.

The random seed only varies presentation. It never decides the subject of an
image. A source film is selected only when it matches the spoken beat; otherwise
the system uses a more accurate still, document or map.

## Runtime and asset budget (12–60 minutes)

The supported runtime is **12–60 minutes including the midroll and outro**. The
adaptive planner uses **7–21 chapters**; 21 is a hard ceiling and the final QA
rejects any assembled master outside the 12–60 minute window before upload.

| Episode runtime | Visual beats | Source-film beats (about 30%) | Photos/docs/maps/data | Approx. assets with split screens |
|---|---:|---:|---:|---:|
| **12 min** | 48–72 | 14–22 | 34–50 | 55–80 |
| **20 min** | 80–100 | 24–30 | 56–70 | 90–115 |
| **30 min** | 120–150 | 36–45 | 84–105 | 140–170 |
| **40 min** | 160–200 | 48–60 | 112–140 | 185–220 |
| **60 min** | 240–300 | 72–90 | 168–210 | 275–345 |

For example, a 20-minute episode at 1,200 seconds normally contains **80–100
visual beats**, including **24–30 source-film beats** and **56–70 still/document/
map/data beats**.

These are targets rather than a reason to force irrelevant media. Exact-event
archive always wins. If a Commons film search has no relevant result, the visual
director falls back to a sourced still and finally to the already verified event
archive. A short film excerpt holds its final authentic frame if necessary; it
never visibly loops inside the same beat.

## Editorial design system

The visual language is an original Behance-inspired editorial/museum system:

- warm ivory, charcoal, oxblood and muted brass;
- strong asymmetric grids and generous negative space;
- Montserrat display type, Space Grotesk supporting type, compact mono metadata;
- quiet sentence-case captions instead of oversized Shorts captions;
- authentic archive full-screen, portrait/document plates, two-source comparisons,
  cartographic context and verified data cards;
- 0.55 s cross-dissolves, restrained Ken Burns motion, fine grain and no white-cut
  flash, radar/laser/whip effects or permanent `V41 SOURCE LEDGER` banner;
- a matching collector's-edition interstitial and a **unique AI cinematic thumbnail** for every episode.

## Unique AI thumbnail packaging

Every NAPOLEON episode generates fresh **16:9 AI cinematic key art** matched to its
subject, then adds the channel's large white + crimson top-bar headline. Apartment
and housing stories use architectural cutaways; underground, naval, aviation and
other subjects receive their own suitable compositions. A deterministic episode
seed changes the art direction while the topic and script keep the image relevant.

AI is restricted to this YouTube packaging layer. It does **not** replace the
archive-led documentary picture edit. The thumbnail generator has **no stock or
real-photo fallback**: if fresh AI key art cannot be produced, the build stops
before upload rather than reusing a cover or silently changing the packaging style.
The final 1280×720 JPEG and clean AI key art are uploaded as workflow QA artifacts,
with their hashes and prompt metadata in `v41_napoleon_16x9_ai_thumbnail.json`.

## Daily publication and production budget

The workflow runs **once per day at 08:00 UTC** (its `every_2days` filename is a
legacy name only). Each successful build selects an unused topic, checks the
YouTube route and target slot, uploads privately, applies the unique AI cover,
and schedules a native **20:00 America/New_York** release. Duplicate local-day and
YouTube-slot guards remain active. Publication is YouTube-only and continues on
an open-ended daily schedule; there is no finite episode-count cutoff.

Quality takes priority over speed: chapters render in parallel with **x264 fast /
CRF17**, using a target production budget of approximately **60 minutes**. The
12–60 minute runtime guard applies to the assembled master, not only narration.

## Provenance and QA

Every chapter writes:

```text
ch_XX/visual_beats/visual_plan.json
ch_XX/v41_napoleon_16x9_qa.jpg
```

`visual_plan.json` contains the timestamp, spoken excerpt, query, layout, media
path, Commons description URL, license and credit for every selected source. The
combined episode ledger is written to `state/v41_longform_source_ledger_last.json`.
The YouTube description includes the main fact source plus a bounded list of
visual-source links.

Dynamic Commons retrieval is enabled by default. For an offline test:

```bash
V41_NAPOLEON_DYNAMIC_MEDIA=0 python v41_napoleon_longform.py \
  --topic "Cuban Missile Crisis" --chapters 7 --workers 1 --dry-run
```

Run the focused tests with:

```bash
python -m unittest discover -s tests -v
```
