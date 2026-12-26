
import os
import re
import json
import subprocess
from pathlib import Path

import requests
from faster_whisper import WhisperModel

OUT = Path("output")
WORK = Path("work")
OUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)

URL = os.environ["VIDEO_URL"]
KIND = os.getenv("CONTENT_TYPE", "podcast")
MAX_MINUTES = int(os.getenv("MAX_MINUTES", "20"))
MAX_CLIPS = int(os.getenv("MAX_CLIPS", "5"))
API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

def run(cmd):
    subprocess.run(cmd, check=True)

def download_video():
    output = str(WORK / "source.%(ext)s")
    run([
        "yt-dlp", "--no-playlist",
        "--download-sections", f"*0-{MAX_MINUTES*60}",
        "-f", "bv*[height<=1080]+ba/b",
        "--merge-output-format", "mp4",
        "-o", output, URL
    ])
    files = list(WORK.glob("source.*"))
    videos = [f for f in files if f.suffix in [".mp4", ".mkv", ".webm"]]
    if not videos:
        raise RuntimeError("Video download failed")
    return videos[0]

def transcribe(video):
    audio = WORK / "audio.wav"

    run([
        "ffmpeg", "-y", "-i", str(video),
        "-vn", "-ac", "1", "-ar", "16000",
        str(audio)
    ])

    model = WhisperModel(
        "small",
        device="cpu",
        compute_type="int8"
    )

    segments, info = model.transcribe(
        str(audio),
        vad_filter=True
    )

    rows = []

    for s in segments:
        if s.text.strip():
            rows.append({
                "start": s.start,
                "end": s.end,
                "text": s.text.strip()
            })

    return rows

def score(text):
    if KIND == "gaming":
        keywords = [
            "clutch", "insane", "no way",
            "let's go", "one hp", "win",
            "crazy", "bro", "oh my"
        ]
    else:
        keywords = [
            "secret", "mistake", "truth",
            "honestly", "crazy", "story",
            "important", "never", "why",
            "how", "success"
        ]

    text = text.lower()
    return sum(text.count(k) for k in keywords)

def find_moments(rows):
    duration = 35 if KIND == "gaming" else 60
    candidates = []

    last_end = rows[-1]["end"] if rows else 0

    for start in range(0, int(last_end), 12):
        end = start + duration

        parts = [
            r for r in rows
            if r["start"] < end and r["end"] > start
        ]

        text = " ".join(r["text"] for r in parts)

        if len(text.split()) >= 12:
            candidates.append({
                "start": start,
                "end": min(end, last_end),
                "text": text,
                "score": score(text)
            })

    candidates.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    selected = []

    for item in candidates:
        if all(
            abs(item["start"] - x["start"]) > duration * 0.8
            for x in selected
        ):
            selected.append(item)

        if len(selected) >= MAX_CLIPS:
            break

    return selected

def make_clips(video, rows, moments):
    report = []

    for i, clip in enumerate(moments, 1):
        start = clip["start"]
        end = clip["end"]

        target = OUT / f"short_{i:02d}.mp4"

        run([
            "ffmpeg", "-y",
            "-ss", str(start),
            "-i", str(video),
            "-t", str(end-start),
            "-vf",
            "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-c:a", "aac",
            str(target)
        ])

        report.append({
            "file": str(target),
            "start": start,
            "end": end,
            "transcript": clip["text"]
        })

    (OUT / "report.json").write_text(
        json.dumps(report, indent=2)
    )

def main():
    video = download_video()
    rows = transcribe(video)
    moments = find_moments(rows)
    make_clips(video, rows, moments)

    print("CLIPPING COMPLETED")

if __name__ == "__main__":
    main()
