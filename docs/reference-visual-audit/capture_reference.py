#!/usr/bin/env python3
"""Capture a reference video at exact timestamps and build review sheets.

The source video stays outside Git. Only the requested timestamped JPEG samples,
contact sheets, and objective image metrics are written to the audit directory.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import math
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=True, text=True, capture_output=True)


def timestamp_label(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def capture_frame(source: Path, destination: Path, seconds: int) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Input seeking is fast; accurate_seek plus decoding one output frame keeps
    # the requested timestamp rather than taking an arbitrary scene-change frame.
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-ss", f"{seconds:.3f}", "-accurate_seek", "-i", str(source),
        "-map", "0:v:0", "-frames:v", "1", "-an", "-sn", "-dn",
        "-vf", "scale=640:360:force_original_aspect_ratio=decrease,"
               "pad=640:360:(ow-iw)/2:(oh-ih)/2:color=black",
        "-q:v", "3", "-y", str(destination),
    ])
    if not destination.exists() or destination.stat().st_size < 1000:
        raise RuntimeError(f"Empty capture at {seconds}s: {destination}")
    return destination


def font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    candidates = [
        Path("/usr/share/fonts/truetype/dejavu") / name,
        Path("/usr/share/fonts/dejavu") / name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default()


def frame_metrics(path: Path, previous: np.ndarray | None) -> tuple[dict, np.ndarray]:
    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
        gray_image = image.convert("L")
        gray = np.asarray(gray_image, dtype=np.float32)
        small = np.asarray(gray_image.resize((160, 90), Image.Resampling.BILINEAR), dtype=np.float32)
        edges = np.asarray(gray_image.filter(ImageFilter.FIND_EDGES), dtype=np.float32)
    channel_range = rgb.max(axis=2) - rgb.min(axis=2)
    difference = None if previous is None else float(np.abs(small - previous).mean() / 255.0)
    metrics = {
        "mean_luma_0_255": round(float(gray.mean()), 3),
        "luma_contrast_std": round(float(gray.std()), 3),
        "mean_channel_range": round(float(channel_range.mean()), 3),
        "edge_intensity": round(float(edges.mean()), 3),
        "near_black_pixel_ratio": round(float((gray < 16).mean()), 5),
        "mean_absolute_change_from_previous_sample": None if difference is None else round(difference, 5),
    }
    return metrics, small


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--video-id", required=True)
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.interval <= 0:
        raise ValueError("Sampling interval must be positive")

    probe = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(args.source),
    ])
    duration = float(probe.stdout.strip())
    timestamps = list(range(0, max(1, math.ceil(duration)), args.interval))
    frames_dir = args.output / "frames"
    sheets_dir = args.output / "contact_sheets"
    frames_dir.mkdir(parents=True, exist_ok=True)
    sheets_dir.mkdir(parents=True, exist_ok=True)

    destinations = [
        frames_dir / f"frame_{index:04d}_t{seconds:06d}.jpg"
        for index, seconds in enumerate(timestamps, start=1)
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(capture_frame, args.source, destination, seconds): seconds
            for destination, seconds in zip(destinations, timestamps)
        }
        for future in concurrent.futures.as_completed(futures):
            future.result()

    records = []
    previous = None
    for index, (seconds, path) in enumerate(zip(timestamps, destinations), start=1):
        metrics, previous = frame_metrics(path, previous)
        records.append({
            "sample": index,
            "timestamp_seconds": seconds,
            "timestamp": timestamp_label(seconds),
            "file": str(path.relative_to(args.output)),
            **metrics,
        })

    cell_w, image_h, label_h = 480, 270, 34
    columns, rows = 4, 4
    per_sheet = columns * rows
    sheet_count = math.ceil(len(records) / per_sheet)
    title_font = font(22, bold=True)
    label_font = font(19, bold=True)
    small_font = font(16)
    for sheet_index in range(sheet_count):
        header_h = 54
        sheet = Image.new("RGB", (cell_w * columns, header_h + rows * (image_h + label_h)), "#101114")
        draw = ImageDraw.Draw(sheet)
        draw.text((18, 13), (
            f"WARNOCTIS  |  {args.video_id}  |  EXACT {args.interval}-SECOND SAMPLES  |  "
            f"SHEET {sheet_index + 1:02d}/{sheet_count:02d}"
        ), font=title_font, fill="#f3f1e9")
        chunk = records[sheet_index * per_sheet:(sheet_index + 1) * per_sheet]
        for cell_index, record in enumerate(chunk):
            row, column = divmod(cell_index, columns)
            x = column * cell_w
            y = header_h + row * (image_h + label_h)
            with Image.open(args.output / record["file"]) as source_image:
                thumb = ImageOps.fit(source_image.convert("RGB"), (cell_w, image_h), method=Image.Resampling.LANCZOS)
                sheet.paste(thumb, (x, y))
            draw.rectangle((x, y + image_h, x + cell_w, y + image_h + label_h), fill="#191b20")
            draw.text((x + 12, y + image_h + 5), (
                f"{record['timestamp']}   |   sample {record['sample']:03d}"
            ), font=label_font, fill="#ffffff")
            draw.rectangle((x, y, x + cell_w - 1, y + image_h + label_h - 1), outline="#41444b", width=1)
        sheet_path = sheets_dir / f"sheet_{sheet_index + 1:02d}.jpg"
        sheet.save(sheet_path, quality=91, optimize=True, progressive=True)

    payload = {
        "video_id": args.video_id,
        "source_duration_seconds": duration,
        "sampling_interval_seconds": args.interval,
        "sampling_method": "independent accurate-seek decode at t=0,5,10,...; no scene-based selection",
        "frame_dimensions": [640, 360],
        "sample_count": len(records),
        "contact_sheet_count": sheet_count,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "samples": records,
    }
    (args.output / "audit_metrics.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (args.output / "REPORT.md").write_text(
        "# Warnoctis reference: exact five-second visual audit\n\n"
        f"- Video ID: `{args.video_id}`\n"
        f"- Probed duration: **{duration:.3f} seconds**\n"
        f"- Samples: **{len(records)}**, at exact timestamps `0, 5, 10, ...`\n"
        f"- Contact sheets: **{sheet_count}** (16 chronological samples per sheet)\n"
        "- Every sampled frame is retained under `frames/`; no stock imagery or AI reconstruction was used.\n"
        "- `audit_metrics.json` records objective luminance, colour, edge and inter-sample-change measurements.\n\n"
        "The editorial analysis is written only after visual review of these chronological sheets.\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "duration_seconds": duration,
        "sample_count": len(records),
        "contact_sheet_count": sheet_count,
        "output": str(args.output),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
