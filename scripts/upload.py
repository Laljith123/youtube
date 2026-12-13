"""Upload today's Short to YouTube with the Data API (resumable upload, OAuth)."""
import argparse
import json
import sys
from pathlib import Path

import requests

from common import DATA, access_token, append_csv, load_config, today

UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", type=int, required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    cfg = load_config()
    fill = {"day": args.day, "next_day": args.day + 1}
    body = {
        "snippet": {
            "title": cfg["title_template"].format(**fill)[:100],
            "description": cfg["description_template"].format(**fill),
            "tags": [t.format(**fill) for t in cfg["tags"]],
            "categoryId": cfg["category_id"],
        },
        "status": {"privacyStatus": cfg["privacy"], "selfDeclaredMadeForKids": False},
    }
    if args.dry_run:
        print("Dry run, not uploading:\n" + json.dumps(body, indent=2, ensure_ascii=False))
        return
    token = access_token()
    if not token:
        sys.exit("OAuth secrets missing: set YT_CLIENT_ID, YT_CLIENT_SECRET and YT_REFRESH_TOKEN")

    path = Path(args.file)
    size = path.stat().st_size
    init = requests.post(
        UPLOAD_URL,
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
        data=json.dumps(body),
        timeout=60,
    )
    init.raise_for_status()
    with open(path, "rb") as f:
        r = requests.put(init.headers["Location"], data=f,
                         headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4", "Content-Length": str(size)},
                         timeout=600)
    if not r.ok:
        sys.exit(f"Upload failed: {r.status_code} {r.text[:500]}")
    vid = r.json()["id"]
    append_csv(DATA / "uploads.csv",
               [{"date": today().isoformat(), "day": args.day, "video_id": vid, "title": body["snippet"]["title"],
                 "privacy": cfg["privacy"], "url": f"https://youtube.com/shorts/{vid}"}],
               ["date", "day", "video_id", "title", "privacy", "url"])
    print(f"Uploaded Day {args.day}: https://youtube.com/shorts/{vid}")


if __name__ == "__main__":
    main()
