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

## Important Quota & Free Minutes Setup
1. **Separate Free Google Cloud Project ($0):** Peak day uses `4 × 1,600 + 1,650 = 8,050 / 10,000` free YouTube Data API v3 units. Always keep **Behind The Curtain** and **The Daily Archive** on **2 separate FREE Google Cloud Projects** so each channel gets its own full `10,000 units/day`!
2. **Unlimited Free GitHub Actions Minutes:** Keep this repo **Public** to receive **UNLIMITED free GitHub Actions minutes** (GitHub Secrets remain 100% encrypted and hidden; `.gitignore` blocks all credentials). On Private repos, parallel rendering keeps combined 2-channel usage around `~1,250–1,450 / 2,000` free minutes/month.
3. **Important Windows Upload Note:** Push this repo via `git push` (not web drag-and-drop), because GitHub's web uploader silently skips hidden `.github/workflows/` folders.
4. **Phone Verification:** Verify the channel once at `youtube.com/verify` so custom thumbnails (`thumbnails.set`) and videos >15 minutes publish automatically without HTTP 403 errors.
