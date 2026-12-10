"""Daily automation script.

The Claude remote agent runs this after:
1. Downloading state files from Drive to /tmp/auto_state/
2. pip install -r requirements.txt

Usage:
    python run_daily.py \
        --state-dir /tmp/auto_state \
        --cookies /tmp/auto_state/cookies.json \
        [--dry-run]

Output:
    /tmp/auto_state/state_updated.json  — updated state (agent uploads back to Drive)
    stdout summary of what was done
"""
import argparse, json, re, subprocess, sys, time
from pathlib import Path

from youtube_helpers import get_channel_videos, get_video_meta, get_transcript, parse_title
from note_api import post_and_publish
import watchwiki_api as ww


def load_json(path: Path) -> dict | list:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_processed_ids(state: dict) -> set[str]:
    ids = set()
    for item in state.get("articles", []):
        for vid_id in item.get("video_ids", []):
            ids.add(vid_id)
    return ids


def find_plan_item(title: str, plan: list) -> dict | None:
    """Find matching item in merged_plan.json by video title."""
    for item in plan:
        for v in item.get("videos", []):
            if v.get("raw_title", "") == title or v.get("id", "") in title:
                return item
    return None


def find_drive_folder(model: str, folders: dict) -> dict | None:
    """Look up Drive folder by model number. Try exact, then prefix."""
    if model in folders:
        return folders[model]
    for key, val in folders.items():
        if model.startswith(key) or key.startswith(model.split(" ")[0]):
            return val
    return None


def download_drive_images_mcp(folder_id: str, out_dir: Path) -> list[Path]:
    """
    Placeholder: in the remote routine, the Claude agent itself
    downloads images via Drive MCP before calling this script.
    This function just reads pre-downloaded images from out_dir.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    imgs = sorted(
        p for p in out_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    return imgs


def upload_images_to_watchwiki(imgs: list[Path], title: str) -> list[int]:
    ids = []
    for img in imgs:
        try:
            mid = ww.upload_media_path(img, title=title, alt=title)
            print(f"    uploaded {img.name} -> media ID {mid}")
            ids.append(mid)
        except Exception as e:
            print(f"    upload FAILED {img.name}: {e}", file=sys.stderr)
    return ids


def get_or_create_category(name: str, parent: int, slug: str, all_cats: list) -> int:
    for c in all_cats:
        if c.get("name") == name or c.get("slug") == slug:
            return c["id"]
    resp = ww.create_category(name=name, parent=parent, slug=slug)
    new_id = resp.get("id") or resp.get("data", {}).get("id")
    all_cats.append({"id": new_id, "name": name, "slug": slug, "parent": parent})
    return new_id


def to_slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^\w]", "-", text.lower())).strip("-")


def process_video_group(
    group: dict,  # {title, maker, series, model, videos:[{id,raw_title}], ...}
    state: dict,
    cookies_path: str,
    state_dir: Path,
    all_cats: list,
    dry_run: bool,
) -> bool:
    title = group["title"]
    maker = group["maker"]
    series = group["series"]
    model = group["model"]
    video_ids = [v["id"] for v in group["videos"]]
    descriptions = [v.get("description", "") for v in group["videos"]]

    print(f"\n=== {title} ===")
    print(f"    videos: {video_ids}")

    if dry_run:
        print("    [dry-run] skipping actual posting")
        return True

    # ----- watchwiki -----
    ww_result = {}
    try:
        # Find or create category hierarchy
        maker_slug = to_slug(maker)
        series_slug = to_slug(series)
        model_slug = to_slug(model)

        maker_cat_id = get_or_create_category(maker, 0, maker_slug, all_cats)
        series_cat_id = get_or_create_category(series, maker_cat_id, f"{maker_slug}-{series_slug}", all_cats)

        # Upload images if pre-downloaded
        img_dir = state_dir / "images" / model_slug
        imgs = download_drive_images_mcp("", img_dir)
        image_ids = upload_images_to_watchwiki(imgs, title)

        featured = image_ids[0] if image_ids else 0

        content = ww.build_model_content(
            maker=maker, series=series, model=model,
            description=descriptions[0] if descriptions else "",
            video_ids=video_ids,
            image_ids=image_ids,
            maker_cat_id=maker_cat_id,
            series_cat_id=series_cat_id,
        )
        post_resp = ww.create_post(
            title=title,
            content=content,
            slug=model_slug,
            categories=[series_cat_id],
            featured_media=featured,
            excerpt=f"{maker} {series} {model}の紹介動画と詳細情報",
        )
        ww_id = post_resp.get("id") or post_resp.get("data", {}).get("id")
        ww_url = f"https://watchwiki.jp/brand/{maker_slug}/{series_slug}/{model_slug}/"
        print(f"    watchwiki post ID: {ww_id}  url: {ww_url}")
        ww_result = {"post_id": ww_id, "url": ww_url}
    except Exception as e:
        print(f"    watchwiki FAILED: {e}", file=sys.stderr)
        ww_result = {"error": str(e)}

    # ----- note.com -----
    note_result = {}
    try:
        result = post_and_publish(
            cookies_path=cookies_path,
            title=title,
            descriptions=descriptions,
            video_ids=video_ids,
        )
        print(f"    note: {result['url']}  published={result['published']}")
        note_result = result
    except Exception as e:
        print(f"    note FAILED: {e}", file=sys.stderr)
        note_result = {"error": str(e)}

    # Record in state
    state.setdefault("articles", []).append({
        "title": title,
        "maker": maker,
        "series": series,
        "model": model,
        "video_ids": video_ids,
        "note": note_result,
        "watchwiki": ww_result,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })

    return "error" not in note_result or "error" not in ww_result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-dir", default="/tmp/auto_state")
    ap.add_argument("--cookies", default="/tmp/auto_state/cookies.json")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    state_dir = Path(args.state_dir)
    state_path = state_dir / "state.json"
    plan_path = state_dir / "merged_plan.json"
    folders_path = state_dir / "drive_folders.json"

    state = load_json(state_path) if state_path.exists() else {"articles": [], "last_run": None}
    plan = load_json(plan_path) if plan_path.exists() else []
    folders = load_json(folders_path) if folders_path.exists() else {}

    processed_ids = get_processed_ids(state)
    print(f"Processed video IDs so far: {len(processed_ids)}")

    # Fetch latest channel videos
    print("Fetching YouTube channel playlist...")
    try:
        channel_videos = get_channel_videos()
    except Exception as e:
        print(f"ERROR fetching channel: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Channel has {len(channel_videos)} videos total")

    # Find new video IDs not yet processed
    new_videos = [v for v in channel_videos if v["id"] not in processed_ids]
    print(f"New videos to process: {len(new_videos)}")

    if not new_videos:
        print("Nothing new. Done.")
        state["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        save_json(state_dir / "state_updated.json", state)
        return

    # Group new videos by plan item or parse title
    # Build groups: {title, maker, series, model, videos:[{id, raw_title, description}]}
    groups = []
    all_cats = ww.get_categories()

    # First pass: match against existing plan
    matched_ids = set()
    for item in plan:
        item_vids = [v["id"] for v in item.get("videos", [])]
        new_in_item = [v for v in item_vids if v in {nv["id"] for nv in new_videos}]
        if not new_in_item:
            continue
        # Fetch meta for new videos in this item
        enriched_videos = []
        for v in item.get("videos", []):
            if v["id"] not in processed_ids:
                try:
                    meta = get_video_meta(v["id"])
                    enriched_videos.append({
                        "id": v["id"],
                        "raw_title": v.get("raw_title", meta["title"]),
                        "description": meta.get("description", ""),
                    })
                    matched_ids.add(v["id"])
                except Exception as e:
                    print(f"  meta fetch failed {v['id']}: {e}", file=sys.stderr)
        if enriched_videos:
            groups.append({
                "title": item["title"],
                "maker": item.get("maker", ""),
                "series": item.get("series", ""),
                "model": item.get("model", ""),
                "videos": enriched_videos,
            })

    # Second pass: unmatched new videos → parse title
    for nv in new_videos:
        if nv["id"] in matched_ids:
            continue
        try:
            meta = get_video_meta(nv["id"])
        except Exception as e:
            print(f"  meta fetch failed {nv['id']}: {e}", file=sys.stderr)
            continue
        parsed = parse_title(meta["title"])
        groups.append({
            "title": meta["title"],
            "maker": parsed["maker"],
            "series": parsed["series"],
            "model": parsed["model"],
            "videos": [{
                "id": nv["id"],
                "raw_title": meta["title"],
                "description": meta.get("description", ""),
            }],
        })

    print(f"Groups to post: {len(groups)}")

    success = 0
    for group in groups:
        ok = process_video_group(
            group=group,
            state=state,
            cookies_path=args.cookies,
            state_dir=state_dir,
            all_cats=all_cats,
            dry_run=args.dry_run,
        )
        if ok:
            success += 1

    state["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    output_path = state_dir / "state_updated.json"
    save_json(output_path, state)
    print(f"\n=== DONE: {success}/{len(groups)} groups OK. State saved to {output_path} ===")


if __name__ == "__main__":
    main()
