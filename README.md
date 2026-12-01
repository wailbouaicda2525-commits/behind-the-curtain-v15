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
- **NAPOLEON VVS — 4 Daily Archive Stories (`9:16`, TikTok + Facebook Reels):**
  `napoleon_vvs.yml` → build at `xx:15`, publish at **18:30 / 20:30** (Europe peak) and **00:30 / 02:30** (America peak) Africa/Algiers = 17:30 / 19:30 / 23:30 / 01:30 UTC = **12:30 / 14:30 / 18:30 / 20:30 US Eastern**.
  - **TikTok one-frame clean cover ("Sunny Day" style):** `tiktok_oneframe_cover.py` renders the clean cover (real sourced photo in crimson duotone + hairline frame + the big story name only), bakes it into **frame 0 only — 1/30 s = 0.033 s** — of a TikTok-only copy and the post goes out with Buffer `thumbnailOffset = 0` (ms). Frame 0 is *replaced*, not prepended: frame count, duration and the audio stream stay identical to the master, so viewers go straight into the live story and sound from second 0. The master story (Facebook Reels) never shows a cover card.
  - QA fails closed unless the baked copy has the same frame count/duration, a byte-identical audio stream, frame 0 ≈ cover and the first live frame ≈ master. Evidence (`tiktok_oneframe_cover.png`, `tiktok_oneframe_proof.jpg`, `tiktok_oneframe_report.json`) is attached to the workflow run.
  - Owner switch: `V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED=1` + `V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN=OWNER-APPROVED-TIKTOK-ONEFRAME-CLEAN-COVER-2026-12-01` (set in the workflow). Without them the legacy no-thumbnail request is kept.
  - Standalone: `python3 tiktok_oneframe_cover.py --plan /tmp/napoleon_vvs_eu-2030/plan.json` or `--video story.mp4 --name "EAST BERLIN" --photo archive.jpg`.
- **Second TikTok channel — a NEW story every 4 hours at a random minute (`napoleon_vvs_channel2.yml`):**
  Build anchors `0 3,7,11,15,19,23 * * *` UTC; each run builds a story that **neither channel has used** (`--exclude-history`), waits until `anchor + random(70..135 min)` (`napoleon_channel2_schedule.py`, `SystemRandom`, never the same clock minute as the last 12 posts, every window ≥ 30 min away from channel 1's fixed slots) and publishes to the **second TikTok channel only** (`--tiktok-channel secondary`, no Facebook). Publish windows (UTC → US Eastern): 04:10–05:15 → 23:10–00:15 · 08:10–09:15 → 03:10–04:15 (EU morning) · 12:10–13:15 → 07:10–08:15 · 16:10–16:50 → 11:10–11:50 · 20:10–21:15 → 15:10–16:15 (4 PM peak) · 00:10–00:55 → 19:10–19:55 (evening prime). The same one-frame clean cover is applied.
  - Fails closed without `V41_NAPOLEON_TIKTOK_CHANNEL2_ENABLED=1` + `V41_NAPOLEON_TIKTOK_CHANNEL2_APPROVAL_TOKEN=OWNER-APPROVED-SECOND-TIKTOK-CHANNEL-2026-12-01` **and** the secret `BUFFER_BTC_TIKTOK_CHANNEL_2_NAME` = @handle of the second TikTok account (or `BUFFER_BTC_TIKTOK_CHANNEL_2_ID` = its Buffer id). It must differ from channel 1 (`@behind.the.curtai840`), must be a connected TikTok channel in Buffer, never `@lastmapstanding`. `python3 buffer_list_tiktok_channels.py` lists the connected channels.
  - State: `state/napoleon_vvs_history_ch2.json`, `state/napoleon_vvs_ch2_receipt.json`, `state/napoleon_vvs_ch2_source_manifest_last.json`.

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
| `BUFFER_BTC_TIKTOK_CHANNEL_2_NAME` (or `BUFFER_BTC_TIKTOK_CHANNEL_2_ID`) | TikTok channel 2 | **@handle of the second TikTok account** connected in Buffer (e.g. `@my.second.account`) — or its Buffer id. Must differ from channel 1 (`@behind.the.curtai840`); `napoleon_vvs_channel2.yml` skips cleanly without it |
| `FB_PAGE_ID` / `FB_PAGE_ACCESS_TOKEN` | Facebook Reels | Page credentials for the Reels cross-post (channel 1 only) |

## Important Quota & Free Minutes Setup
1. **Separate Free Google Cloud Project ($0):** Peak day uses `4 × 1,600 + 1,650 = 8,050 / 10,000` free YouTube Data API v3 units. Always keep **Behind The Curtain** and **The Daily Archive** on **2 separate FREE Google Cloud Projects** so each channel gets its own full `10,000 units/day`!
2. **Unlimited Free GitHub Actions Minutes:** Keep this repo **Public** to receive **UNLIMITED free GitHub Actions minutes** (GitHub Secrets remain 100% encrypted and hidden; `.gitignore` blocks all credentials). On Private repos, parallel rendering keeps combined 2-channel usage around `~1,250–1,450 / 2,000` free minutes/month.
3. **Important Windows Upload Note:** Push this repo via `git push` (not web drag-and-drop), because GitHub's web uploader silently skips hidden `.github/workflows/` folders.
4. **Phone Verification:** Verify the channel once at `youtube.com/verify` so custom thumbnails (`thumbnails.set`) and videos >15 minutes publish automatically without HTTP 403 errors.
