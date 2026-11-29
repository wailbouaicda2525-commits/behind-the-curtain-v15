#!/usr/bin/env python3
"""
Syncs the Book Collector's Edition promo block in EVERY already-published YouTube video
on this channel from `channel_config.json` (strips any legacy whop.com / Save 33% / $19.99
lines & replaces chapter labels cleanly while preserving titles, tags, timestamps, and story text).
"""
import json, os, re, time
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def build_yt():
    cid = os.environ.get("YOUTUBE_CLIENT_ID") or os.environ.get("YT_CLIENT_ID")
    csec = os.environ.get("YOUTUBE_CLIENT_SECRET") or os.environ.get("YT_CLIENT_SECRET")
    rtok = os.environ.get("YOUTUBE_REFRESH_TOKEN") or os.environ.get("YT_REFRESH_TOKEN")
    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)

def get_promo_block(cfg):
    footer = cfg["description_footer"]
    # Extract top book-promo section (everything before channel bio paragraph)
    for marker in ("\n\nBehind The Curtain uncovers", "\n\nEvery day on History Unsealed"):
        if marker in footer:
            return footer.split(marker, 1)[0].strip()
    return footer.strip()

def clean_description(desc, new_promo):
    if not desc:
        return desc, False
    orig = desc

    # 1) Fix documentary midroll chapter label if present
    desc = desc.replace("Official Illustrated Collector's Books (Save 33%)", "Official Illustrated Collector's Books (Available Now on Amazon)")
    desc = desc.replace("Official Illustrated Collector's Books (Coming Soon to Amazon)", "Official Illustrated Collector's Books (Available Now on Amazon)")
    desc = desc.replace("Official Illustrated Collector's Books (Available Now on Amazon Kindle)", "Official Illustrated Collector's Books (Available Now on Amazon)")

    # 2) Replace existing 📚 promo block right up to channel bio (or end of block)
    pattern_bio = re.compile(
        r"📚\s*(?:OFFICIAL ILLUSTRATED|GET THE OFFICIAL ILLUSTRATED).*?(?=\n\n(?:Behind The Curtain uncovers|Every day on History Unsealed))",
        flags=re.DOTALL,
    )
    if pattern_bio.search(desc):
        desc = pattern_bio.sub(new_promo, desc, count=1)
    elif "whop.com" in desc.lower():
        # Fallback: strip any line containing whop.com, SAVE 33%, Official Publishing Store, or $19.99 bundle
        kept = []
        skip_next_blank = False
        for ln in desc.splitlines():
            low = ln.lower()
            if any(k in low for k in (
                "whop.com",
                "save 33%",
                "official publishing store",
                "full publishing store",
                "collector's bundle",
                "both books bundle",
                "official illustrated collector's books",
                "get the official illustrated collector",
                "tap link below or in our channel bio",
            )):
                skip_next_blank = True
                continue
            if skip_next_blank and not ln.strip():
                skip_next_blank = False
                continue
            skip_next_blank = False
            kept.append(ln)
        desc = "\n".join(kept)
        # Re-insert clean teaser right before channel bio if present
        for marker in ("Behind The Curtain uncovers", "Every day on History Unsealed"):
            if marker in desc and new_promo not in desc:
                desc = desc.replace(marker, new_promo + "\n\n" + marker, 1)
                break

    # Safety sweep: never allow any stray whop.com URL to survive
    if "whop.com" in desc.lower():
        desc = "\n".join(ln for ln in desc.splitlines() if "whop.com" not in ln.lower())

    desc = re.sub(r"\n{3,}", "\n\n", desc).strip()
    return desc, (desc != orig)

def main():
    cfg = json.load(open(os.path.join(BASE_DIR, "channel_config.json"), encoding="utf-8"))
    new_promo = get_promo_block(cfg)
    yt = build_yt()
    ch = yt.channels().list(part="contentDetails,snippet", mine=True).execute()["items"][0]
    cname = ch["snippet"]["title"]
    uploads_pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    print(f"=== SYNCING LIVE YOUTUBE DESCRIPTIONS ON: {cname} ===", flush=True)

    vids = []
    page_token = None
    while True:
        pl = yt.playlistItems().list(
            part="contentDetails",
            playlistId=uploads_pl,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        vids.extend(it["contentDetails"]["videoId"] for it in pl.get("items", []))
        page_token = pl.get("nextPageToken")
        if not page_token or len(vids) >= 200:
            break

    print(f"Found {len(vids)} uploaded videos.", flush=True)
    updated, skipped = 0, 0

    for i in range(0, len(vids), 50):
        batch = vids[i:i + 50]
        resp = yt.videos().list(part="snippet,localizations", id=",".join(batch)).execute()
        for v in resp.get("items", []):
            vid = v["id"]
            snip = v["snippet"]
            locs = v.get("localizations") or {}

            new_desc, desc_changed = clean_description(snip.get("description", ""), new_promo)
            loc_changed = False
            new_locs = {}
            for lang, ldata in locs.items():
                ld = ldata.get("description", "")
                if "whop.com" in ld.lower() or "save 33%" in ld.lower() or "19.99" in ld:
                    cleaned_ld, chg = clean_description(ld, new_promo)
                    if chg:
                        loc_changed = True
                    new_locs[lang] = {"title": ldata.get("title", ""), "description": cleaned_ld}
                else:
                    new_locs[lang] = ldata

            if not desc_changed and not loc_changed:
                skipped += 1
                continue

            body = {
                "id": vid,
                "snippet": {
                    "title": snip["title"],
                    "description": new_desc,
                    "categoryId": snip.get("categoryId", "27"),
                },
            }
            if snip.get("tags"):
                body["snippet"]["tags"] = snip["tags"]
            if snip.get("defaultLanguage"):
                body["snippet"]["defaultLanguage"] = snip["defaultLanguage"]
            if snip.get("defaultAudioLanguage"):
                body["snippet"]["defaultAudioLanguage"] = snip["defaultAudioLanguage"]

            parts = ["snippet"]
            if loc_changed and new_locs:
                body["localizations"] = new_locs
                parts.append("localizations")

            try:
                yt.videos().update(part=",".join(parts), body=body).execute()
            except Exception as _qerr:
                if "quotaExceeded" in str(_qerr):
                    print(f"[QUOTA PAUSE] Hit YouTube daily quota after {updated} updates; remaining videos will auto-sync after 08:00 UTC reset.", flush=True)
                    break
                raise
            updated += 1
            print(f"  [CLEANED] {vid} | {snip['title'][:58]}", flush=True)
            time.sleep(0.35)

    print(f"=== DONE: {updated} videos updated, {skipped} already clean ===", flush=True)

if __name__ == "__main__":
    main()
