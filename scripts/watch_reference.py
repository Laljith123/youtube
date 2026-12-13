"""Check the reference channel's public uploads every day and learn format ideas from them.

Only public numbers are read (title, length, publish time, views). Nothing is downloaded
or re-uploaded. Output:
  data/reference/videos.csv     daily snapshot of every public upload
  data/reference/insights.json  best length and posting hour, used by the renderer
"""
import datetime as dt
import os
import statistics
import sys
from collections import defaultdict

import requests

from common import DATA, append_csv, load_config, parse_iso_duration, today, write_json

API = "https://www.googleapis.com/youtube/v3"


def get(path, **params):
    params["key"] = os.environ["YT_API_KEY"]
    r = requests.get(f"{API}/{path}", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def main():
    if not os.environ.get("YT_API_KEY"):
        print("YT_API_KEY not set, skipping reference check")
        return
    cfg = load_config()
    handle = cfg["reference_channel"]
    ch = get("channels", part="contentDetails,statistics,snippet", forHandle=handle)["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]

    ids, token = [], None
    while len(ids) < 200:
        page = get("playlistItems", part="contentDetails", playlistId=uploads, maxResults=50, **({"pageToken": token} if token else {}))
        ids += [i["contentDetails"]["videoId"] for i in page["items"]]
        token = page.get("nextPageToken")
        if not token:
            break

    videos = []
    for i in range(0, len(ids), 50):
        for v in get("videos", part="snippet,statistics,contentDetails", id=",".join(ids[i : i + 50]))["items"]:
            videos.append(
                {
                    "snapshot_date": today().isoformat(),
                    "video_id": v["id"],
                    "title": v["snippet"]["title"],
                    "published_at": v["snippet"]["publishedAt"],
                    "seconds": parse_iso_duration(v["contentDetails"]["duration"]),
                    "views": int(v["statistics"].get("viewCount", 0)),
                    "likes": int(v["statistics"].get("likeCount", 0)),
                    "comments": int(v["statistics"].get("commentCount", 0)),
                }
            )

    append_csv(DATA / "reference" / "videos.csv", videos, list(videos[0].keys()) if videos else [])
    append_csv(
        DATA / "reference" / "channel.csv",
        [{"date": today().isoformat(), "handle": handle, "subscribers": ch["statistics"].get("subscriberCount"),
          "views": ch["statistics"].get("viewCount"), "videos": ch["statistics"].get("videoCount")}],
        ["date", "handle", "subscribers", "views", "videos"],
    )

    # Which length bucket and which UTC hour get the most views (median)?
    by_len, by_hour = defaultdict(list), defaultdict(list)
    for v in videos:
        if v["seconds"] <= 60:
            by_len[min(v["seconds"] // 5 * 5, 40)].append(v["views"])
        hour = dt.datetime.fromisoformat(v["published_at"].replace("Z", "+00:00")).hour
        by_hour[hour].append(v["views"])
    best_len = max(by_len, key=lambda k: statistics.median(by_len[k])) if by_len else None
    best_hour = max(by_hour, key=lambda k: statistics.median(by_hour[k])) if by_hour else None
    newest = sorted(videos, key=lambda v: v["published_at"], reverse=True)[:5]
    write_json(
        DATA / "reference" / "insights.json",
        {
            "checked": today().isoformat(),
            "channel": handle,
            "videos_seen": len(videos),
            "best_length_bucket_seconds": best_len,
            "best_publish_hour_utc": best_hour,
            "newest_titles": [v["title"] for v in newest],
            "top_videos": [
                {k: v[k] for k in ("video_id", "title", "seconds", "views")}
                for v in sorted(videos, key=lambda v: -v["views"])[:5]
            ],
        },
    )
    print(f"Reference {handle}: {len(videos)} videos, best length ~{best_len}s, best hour {best_hour}:00 UTC")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never block the daily upload because of the reference check
        print(f"Reference check failed: {e}", file=sys.stderr)
