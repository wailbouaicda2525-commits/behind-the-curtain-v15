# BEHIND THE CURTAIN — V15 BEAST 100% Zero-Touch YouTube Autopilot ($0/month)

Autonomous **Tier-1 US / Anglosphere** Cold War, CIA/KGB, Nuclear Close Calls & Secret History YouTube factory powered by **V15 BEAST MODE** (`en-GB-RyanNeural`, Esri Dark 3D Cartography, Real Archival Photography, Oscilloscope + 16-Band Spectrum, Auto High-CTR Thumbnails).

## Publishing Cadence (Fully Automatic)
- **4× Daily V15 BEAST Shorts (`9:16`, 1080×1920 @ 30fps):**
  `daily_shorts_4x.yml` → `0 12,16,20,0 * * *` (07:00, 11:00, 15:00, 19:00 US EST) — powered by a 110+ unique declassified dossier catalog.
- **1× V41 NAPOLEON PREMIUM Documentary EVERY DAY (`16:9`, 1920×1080 @ 24fps + Unique AI Cinematic Thumbnail):**
  `longform_doc_every_2days.yml` (legacy filename) → production starts daily at `08:00 UTC`; YouTube publishes natively at **20:00 America/New_York** after route, duplicate-slot and QA checks.
  - **Adaptive Runtime (12 to 60 minutes, including midroll/outro):** **7–21 chapters** driven by verified topic depth, with a hard 60-minute pre-upload guard.
  - **Narration-Led Premium Edit:** Sentence-aware **10–15 second visual beats**, with sourced archival/source-film clips, Commons photos, maps, documents, comparisons and data cards selected for what the narrator is actually saying.
  - **Quality-First Production:** Parallel chapter rendering, `x264 fast / CRF17`, restrained premium audio and per-beat source/license ledgers. The production budget is approximately **60 minutes per daily episode**, with quality taking priority over speed.
   - **Fresh AI Cover Every Episode:** Subject-matched cinematic AI key art with a white + crimson headline. AI is limited to the thumbnail, never substituted for the archival edit. Publication fails closed if fresh AI art is unavailable; stock and reused covers are forbidden.
- **NAPOLEON VVS — ENDLESS PULSE: one NEW story every 4–5 hours, 24/7, no days off, forever (`9:16`, TikTok + Facebook Reels):**
  `napoleon_vvs_pulse.yml` → a GitHub cron fires every 30 min (`*/30 * * * *`); `napoleon_pulse_schedule.py` reads the real publication history (`accepted_at_utc`) and computes `target = last publication + 240 min + deterministic pseudo-random 0..60 min` — the same target for every pulse until a new story lands. No slots, no daily quota, no day boundary. A pulse that is not within 25 min of the target exits in seconds; a due pulse builds a story **never used before**, waits until the target minute, publishes to TikTok (`@behind.the.curtai840`) + Facebook Reels and persists the history, which seeds the next 4–5 h interval. The publisher itself refuses any post closer than `NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS=4` to the previous one, so no workflow combination can double-post. The old fixed-slot workflow `napoleon_vvs.yml` (4/day) is **superseded and disabled** on GitHub.
  - **TikTok one-frame clean cover ("Sunny Day" style):** `tiktok_oneframe_cover.py` renders the clean cover (real sourced photo in crimson duotone + hairline frame + the big story name only), bakes it into **frame 0 only — 1/30 s = 0.033 s** — of a TikTok-only copy and the post goes out with Buffer `thumbnailOffset = 0` (ms). Frame 0 is *replaced*, not prepended: frame count, duration and the audio stream stay identical to the master, so viewers go straight into the live story and sound from second 0. The master story (Facebook Reels) never shows a cover card.
  - QA fails closed unless the baked copy has the same frame count/duration, a byte-identical audio stream, frame 0 ≈ cover and the first live frame ≈ master. Evidence (`tiktok_oneframe_cover.png`, `tiktok_oneframe_proof.jpg`, `tiktok_oneframe_report.json`) is attached to the workflow run.
  - **One NEW miniature per NEW video — generated from continuous values, never a template and never a rotation (owner, 2026-12-01):** `cover_ideas.py` draws every cover from a fresh vector of continuous values — **structure** (name above/below the photo, vertical anchor, photo share), **name position, alignment (left ↔ centred) and letter size**, **the coloured rule** (presence, length, thickness, red), **the red itself** (continuous crimson ↔ oxblood ↔ scarlet ramp; duotone ↔ red wash), **zoom + focus** of the real image, **the frame** (inset, thickness, hairline ↔ red, offset plate) and **hairline ornaments** (none / corner ticks / double rule / diamond / second plate). Seeded by story id + real photo (reproducible), never within distance 0.22 of the last three published ideas, re-rolled until every hard rule holds (grid-safe band, photo ≥ 640×520, name ≤ 3 lines, no overlap). Identity unchanged: paper, RED real image, one thin frame, the big Cinzel name — nothing else. Photos already used by older covers are skipped (`tiktok_cover_photo_sha256`), the composed idea is stored in the history (`tiktok_cover_idea`), and `tiktok_cover_sha256` / `tiktok_cover_unique` prove the cover never repeats.
  - Owner switch: `V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED=1` + `V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN=OWNER-APPROVED-TIKTOK-ONEFRAME-CLEAN-COVER-2026-12-01` (set in the workflow). Without them the legacy no-thumbnail request is kept.
  - Standalone: `python3 tiktok_oneframe_cover.py --plan /tmp/napoleon_vvs_eu-2030/plan.json` or `--video story.mp4 --name "EAST BERLIN" --photo archive.jpg`.
- **Second TikTok channel — ABANDONED on 2026-12-01 (owner decision):** the workflow `napoleon_vvs_channel2.yml` is **disabled** on GitHub and no channel-2 secret was ever added, so it never generated or published anything. Its code (`napoleon_channel2_schedule.py`, the `secondary` routing, `--exclude-history`) stays in the repo for reference only; channel 1 (`@behind.the.curtai840`) is the single TikTok account.

## Required GitHub Secrets (`Settings → Secrets and variables → Actions`)
| Secret | Required | Description |
|---|---|---|
| `YOUTUBE_CLIENT_ID` | **Yes** | Google Cloud OAuth Desktop Client ID (**dedicated free GCP Project #1 for Behind The Curtain**) |
| `YOUTUBE_CLIENT_SECRET` | **Yes** | Google Cloud OAuth Desktop Client Secret |
| `YOUTUBE_REFRESH_TOKEN` | **Yes** | Refresh token generated via `python3 get_refresh_token.py` (authorized on `@behindthecurtainworld`) |
| `GEMINI_API_KEY` | Recommended | Free key from `aistudio.google.com` (100% unique investigative scripts) |
| `GROQ_API_KEY` | Optional | Free backup key from `console.groq.com` (`llama-3.3-70b-versatile`) |
| `TELEGRAM_BOT_TOKEN` | Optional | Telegram bot alerts when each Short / Documentary goes live |
| `TELEGRAM_CHAT_ID` | Optional | Your Telegram chat ID |
| `BUFFER_API_KEY` | TikTok / Reels | Buffer API key (GraphQL) used by the NAPOLEON VVS TikTok publishers |
| `BUFFER_BTC_TIKTOK_CHANNEL_ID` | TikTok | Buffer id of the **first** Behind The Curtain TikTok channel (channel 1) |
| `BUFFER_BTC_TIKTOK_CHANNEL_2_NAME` (or `BUFFER_BTC_TIKTOK_CHANNEL_2_ID`) | **Not needed** | Second TikTok channel abandoned on 2026-12-01 — never add it unless the owner revives channel 2 |
| `FB_PAGE_ID` / `FB_PAGE_ACCESS_TOKEN` | Facebook Reels | Page credentials for the Reels cross-post (channel 1 only) |

## Important Quota & Free Minutes Setup
1. **Separate Free Google Cloud Project ($0):** Peak day uses `4 × 1,600 + 1,650 = 8,050 / 10,000` free YouTube Data API v3 units. Always keep **Behind The Curtain** and **The Daily Archive** on **2 separate FREE Google Cloud Projects** so each channel gets its own full `10,000 units/day`!
2. **Unlimited Free GitHub Actions Minutes:** Keep this repo **Public** to receive **UNLIMITED free GitHub Actions minutes** (GitHub Secrets remain 100% encrypted and hidden; `.gitignore` blocks all credentials). On Private repos, parallel rendering keeps combined 2-channel usage around `~1,250–1,450 / 2,000` free minutes/month.
3. **Important Windows Upload Note:** Push this repo via `git push` (not web drag-and-drop), because GitHub's web uploader silently skips hidden `.github/workflows/` folders.
4. **Phone Verification:** Verify the channel once at `youtube.com/verify` so custom thumbnails (`thumbnails.set`) and videos >15 minutes publish automatically without HTTP 403 errors.
