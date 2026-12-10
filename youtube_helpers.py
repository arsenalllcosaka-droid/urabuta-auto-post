"""YouTube channel scanning and transcript fetching."""
import json, re, subprocess, sys
from typing import Optional


CHANNEL_ID = "UCRMMJAhTeuxwCPL-zJd9KSQ"
CHANNEL_URL = f"https://www.youtube.com/channel/{CHANNEL_ID}"


def get_channel_videos() -> list[dict]:
    """Return list of {id, title, upload_date} for the full channel playlist."""
    out = subprocess.check_output(
        [sys.executable, "-m", "yt_dlp",
         "--flat-playlist", "--print", "%(upload_date)s|%(id)s|%(title)s",
         CHANNEL_URL],
        encoding="utf-8", errors="replace", stderr=subprocess.DEVNULL, timeout=120,
    )
    videos = []
    for line in out.strip().splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3:
            videos.append({"upload_date": parts[0], "id": parts[1], "title": parts[2]})
    return videos


def get_video_meta(video_id: str) -> dict:
    """Fetch title, description, duration via yt-dlp --dump-json."""
    out = subprocess.check_output(
        [sys.executable, "-m", "yt_dlp", "--skip-download", "--dump-json",
         f"https://www.youtube.com/watch?v={video_id}"],
        encoding="utf-8", errors="replace", stderr=subprocess.DEVNULL, timeout=60,
    )
    data = json.loads(out.strip().split("\n")[-1])
    return {
        "id": video_id,
        "title": data.get("title", ""),
        "description": data.get("description", ""),
        "duration": data.get("duration"),
        "upload_date": data.get("upload_date"),
    }


def get_transcript(video_id: str) -> Optional[str]:
    """Fetch Japanese transcript (ja preferred, en auto-caption fallback)."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        try:
            segs = YouTubeTranscriptApi.get_transcript(video_id, languages=["ja"])
        except Exception:
            segs = YouTubeTranscriptApi.get_transcript(video_id, languages=["en"])
        return " ".join(s["text"] for s in segs).strip()
    except Exception as e:
        print(f"  transcript unavailable for {video_id}: {e}", file=sys.stderr)
        return None


def parse_title(title: str) -> dict:
    """
    Parse a video title like "ROLEX　デイトナ　116500LN 黒文字盤" into
    {maker, series, model, slug}.
    Returns best-effort extraction; Claude agent should verify/correct.
    """
    # Normalize separators (全角space, 半角space, tabs)
    parts = re.split(r"[　\s]+", title.strip())
    if len(parts) >= 3:
        maker = parts[0]
        series = parts[1]
        model_parts = parts[2:]
        model = " ".join(model_parts)
    elif len(parts) == 2:
        maker = parts[0]
        series = ""
        model = parts[1]
    else:
        maker = title
        series = ""
        model = title

    slug = re.sub(r"[^\w-]", "-", model.upper()).strip("-")
    slug = re.sub(r"-+", "-", slug).lower()

    return {"maker": maker, "series": series, "model": model, "slug": slug}
