"""watchwiki.jp REST API wrapper (claude-proxy v2)."""
import io, json, re, sys
from pathlib import Path
import requests

BASE = "https://watchwiki.jp/wp-json/claude-proxy/v1"
SECRET = "a18fe979d740c9d2150b318a7ddd4937"


def _headers() -> dict:
    return {
        "X-Claude-Secret": SECRET,
        "Authorization": f"Bearer {SECRET}",
    }


def get_categories() -> list[dict]:
    r = requests.get(f"{BASE}/categories", headers=_headers(), timeout=30)
    r.raise_for_status()
    return r.json()


def create_category(name: str, parent: int = 0, slug: str = "") -> dict:
    payload = {"name": name, "parent": parent}
    if slug:
        payload["slug"] = slug
    r = requests.post(f"{BASE}/category", headers=_headers(), json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def upload_media_bytes(image_bytes: bytes, filename: str, title: str = "", alt: str = "") -> int:
    """Upload raw image bytes. Returns media ID."""
    ext = Path(filename).suffix.lower().lstrip(".")
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(ext, "image/jpeg")
    files = {"file": (filename, io.BytesIO(image_bytes), mime)}
    data = {"title": title or filename, "alt_text": alt or title or filename}
    r = requests.post(f"{BASE}/media", headers=_headers(), files=files, data=data, timeout=60)
    r.raise_for_status()
    resp = r.json()
    return resp.get("id") or resp.get("data", {}).get("id")


def upload_media_path(path: Path, title: str = "", alt: str = "") -> int:
    return upload_media_bytes(path.read_bytes(), path.name, title=title, alt=alt)


def get_post(post_id: int) -> dict:
    r = requests.get(f"{BASE}/post-get", headers=_headers(), params={"id": post_id}, timeout=30)
    r.raise_for_status()
    return r.json()


def create_post(
    title: str,
    content: str,
    status: str = "publish",
    slug: str = "",
    categories: list[int] = None,
    featured_media: int = 0,
    excerpt: str = "",
    tags: list[int] = None,
) -> dict:
    payload = {
        "title": title,
        "content": content,
        "status": status,
    }
    if slug:
        payload["slug"] = slug
    if categories:
        payload["categories"] = categories
    if featured_media:
        payload["featured_media"] = featured_media
    if excerpt:
        payload["excerpt"] = excerpt
    if tags:
        payload["tags"] = tags
    r = requests.post(f"{BASE}/post", headers=_headers(), json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def update_post(post_id: int, **kwargs) -> dict:
    payload = {"id": post_id, **kwargs}
    r = requests.post(f"{BASE}/post-update", headers=_headers(), json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def youtube_embed_block(video_id: str) -> str:
    return (
        f'<figure class="wp-block-embed is-type-video is-provider-youtube wp-block-embed-youtube">'
        f'<div class="wp-block-embed__wrapper">'
        f'https://www.youtube.com/watch?v={video_id}'
        f'</div></figure>'
    )


def build_model_content(
    maker: str,
    series: str,
    model: str,
    description: str,
    video_ids: list[str],
    image_ids: list[int],
    maker_cat_id: int,
    series_cat_id: int,
    arsenal_logo_id: int = 8,
) -> str:
    """Build WordPress block content for a model page."""
    parts = []

    # Gallery block
    if image_ids:
        gallery_items = "".join(
            f'<figure class="wp-block-gallery"><img class="wp-image-{mid}" /></figure>'
            for mid in image_ids
        )
        parts.append(
            f'<!-- wp:gallery {{"linkTo":"none"}} -->'
            f'<figure class="wp-block-gallery has-nested-images">{gallery_items}</figure>'
            f'<!-- /wp:gallery -->'
        )

    # Description paragraph
    if description:
        parts.append(f"<!-- wp:paragraph --><p>{description}</p><!-- /wp:paragraph -->")

    # YouTube embeds
    for vid_id in video_ids:
        parts.append(youtube_embed_block(vid_id))

    # Sponsor footer
    parts.append(
        f'<!-- wp:group --><div class="wp-block-group">'
        f'<p><mark style="background-color:#fff176">スポンサー</mark></p>'
        f'<figure class="wp-block-image"><img class="wp-image-{arsenal_logo_id}" src="" alt="Arsenal"/></figure>'
        f'<p><a href="https://jp.mercari.com/shops/profile/sP8Danxer2CwBrJugjhwEB" target="_blank" rel="noopener">メルカリShops で出品中の時計を見る</a></p>'
        f'</div><!-- /wp:group -->'
    )

    return "\n".join(parts)
