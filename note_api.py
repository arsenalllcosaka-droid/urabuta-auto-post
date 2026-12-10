"""note.com API wrapper (no Selenium).

Authentication: cookies.json from a logged-in browser session.
Cookie refresh needed every ~2 months via note_login_manual.py on local PC.
"""
import json, re, sys, uuid
from pathlib import Path
import requests


SPONSOR_LINES = [
    "スポンサー：浪花宝飾店",
    "メルカリShops はこちら。",
    "https://jp.mercari.com/shops/profile/sP8Danxer2CwBrJugjhwEB",
]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36")


class NoteAPI:
    def __init__(self, cookies_path: str):
        self.sess = requests.Session()
        self.sess.headers.update({
            "User-Agent": UA,
            "Referer": "https://editor.note.com/",
            "X-Requested-With": "XMLHttpRequest",
        })
        self._load_cookies(cookies_path)

    def _load_cookies(self, path: str):
        cookies = json.loads(Path(path).read_text(encoding="utf-8"))
        for c in cookies:
            dom = c.get("domain", "")
            if "note.com" in dom:
                self.sess.cookies.set(
                    c["name"], c["value"],
                    domain=dom.lstrip("."), path=c.get("path", "/"),
                )

    def create_draft(self) -> tuple[int, str]:
        """Create a new empty draft. Returns (internal_id, note_key)."""
        # Try direct API
        resp = self.sess.post(
            "https://note.com/api/v1/text_notes",
            json={},
        )
        if resp.status_code == 200:
            data = resp.json().get("data", {})
            return data["id"], data["key"]

        # Fallback: follow redirect from /new
        resp2 = self.sess.get("https://editor.note.com/new", allow_redirects=True)
        m = re.search(r"/notes/([A-Za-z0-9]+)/edit/", resp2.url)
        if not m:
            raise RuntimeError(f"Could not create draft (status {resp.status_code}, url={resp2.url})")
        key = m.group(1)
        resp3 = self.sess.get(f"https://note.com/api/v3/notes/{key}")
        if resp3.status_code != 200:
            raise RuntimeError(f"Could not fetch note data for {key}")
        internal_id = resp3.json()["data"]["id"]
        return internal_id, key

    def register_youtube_embed(self, video_url: str, note_key: str) -> str:
        """Register a YouTube URL and return its embedded-content-key."""
        resp = self.sess.get(
            "https://note.com/api/v2/embed_by_external_api",
            params={
                "url": video_url,
                "service": "youtube",
                "embeddable_key": note_key,
                "embeddable_type": "Note",
            },
        )
        resp.raise_for_status()
        return resp.json()["data"]["key"]

    def _youtube_figure(self, video_id: str, embed_key: str) -> str:
        uid = str(uuid.uuid4())
        return (
            f'<figure name="{uid}" id="{uid}" '
            f'data-src="https://www.youtube.com/watch?v={video_id}" '
            f'data-identifier="null" embedded-service="youtube" '
            f'embedded-content-key="{embed_key}">'
            f'<span><div style="position:relative;padding-top:56.25%;overflow:hidden">'
            f'<iframe src="https://www.youtube.com/embed/{video_id}?rel=0" '
            f'frameborder="0" allowfullscreen '
            f'style="position:absolute;top:0;left:0;width:100%;height:100%">'
            f'</iframe></div></span></figure>'
        )

    def build_body_html(
        self,
        descriptions: list[str],
        video_ids: list[str],
        note_key: str,
    ) -> str:
        """Build note.com body HTML from descriptions + YouTube embeds + sponsor."""
        parts = []

        # Deduplicate if all descriptions share same opening 100 chars
        prefix = 100
        all_same = (
            len(descriptions) > 1
            and all(len(d) >= prefix and d[:prefix] == descriptions[0][:prefix] for d in descriptions)
        )

        if all_same:
            if descriptions[0]:
                parts.append(f"<p>{descriptions[0]}</p>")
            for vid_id in video_ids:
                try:
                    embed_key = self.register_youtube_embed(
                        f"https://www.youtube.com/watch?v={vid_id}", note_key
                    )
                    parts.append(self._youtube_figure(vid_id, embed_key))
                except Exception as e:
                    print(f"  embed_key failed for {vid_id}: {e}", file=sys.stderr)
                    parts.append(f"<p>https://www.youtube.com/watch?v={vid_id}</p>")
        else:
            for desc, vid_id in zip(descriptions, video_ids):
                if desc:
                    parts.append(f"<p>{desc}</p>")
                try:
                    embed_key = self.register_youtube_embed(
                        f"https://www.youtube.com/watch?v={vid_id}", note_key
                    )
                    parts.append(self._youtube_figure(vid_id, embed_key))
                except Exception as e:
                    print(f"  embed_key failed for {vid_id}: {e}", file=sys.stderr)
                    parts.append(f"<p>https://www.youtube.com/watch?v={vid_id}</p>")

        # Sponsor block
        parts.append("<p>" + "<br>".join(SPONSOR_LINES) + "</p>")

        return "\n".join(parts)

    def save_draft(self, internal_id: int, title: str, body_html: str) -> bool:
        body_len = len(re.sub(r"<[^>]+>", "", body_html))
        resp = self.sess.post(
            "https://note.com/api/v1/text_notes/draft_save",
            params={"id": internal_id, "is_temp_saved": "true"},
            json={
                "body": body_html,
                "body_length": body_len,
                "name": title,
                "index": False,
                "is_lead_form": False,
            },
        )
        if resp.status_code != 200:
            print(f"  save_draft failed: {resp.status_code} {resp.text[:200]}", file=sys.stderr)
        return resp.status_code == 200

    def publish(self, internal_id: int, body_html: str, title: str) -> bool:
        body_len = len(re.sub(r"<[^>]+>", "", body_html))
        resp = self.sess.put(
            f"https://note.com/api/v1/text_notes/{internal_id}",
            json={
                "free_body": body_html,
                "body_length": body_len,
                "name": title,
                "author_ids": [],
                "is_lead_form": False,
                "publish_at": None,
                "status": "published",
            },
        )
        if resp.status_code != 200:
            print(f"  publish failed: {resp.status_code} {resp.text[:200]}", file=sys.stderr)
        return resp.status_code == 200


def post_and_publish(
    cookies_path: str,
    title: str,
    descriptions: list[str],
    video_ids: list[str],
) -> dict:
    """Create, populate, and publish a note.com article. Returns result dict."""
    api = NoteAPI(cookies_path)

    print(f"  Creating draft for: {title}")
    internal_id, note_key = api.create_draft()
    print(f"  draft key={note_key} id={internal_id}")

    body_html = api.build_body_html(descriptions, video_ids, note_key)
    ok = api.save_draft(internal_id, title, body_html)
    print(f"  save_draft: {'OK' if ok else 'FAILED'}")

    published = api.publish(internal_id, body_html, title)
    print(f"  publish: {'OK' if published else 'FAILED'}")

    return {
        "note_key": note_key,
        "internal_id": internal_id,
        "url": f"https://note.com/urabuta_ch/n/{note_key}",
        "editor_url": f"https://editor.note.com/notes/{note_key}/edit/",
        "published": published,
    }
