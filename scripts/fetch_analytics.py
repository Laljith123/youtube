"""Pull your own channel's real numbers and keep the history in the repo.

Output:
  data/history/channel_daily.csv  one row per run: subscribers, total views, video count
  data/history/analytics_daily.csv  per-day views, watch time, subs gained (YouTube Analytics API)
  data/history/my_videos.csv      per-video snapshot for your recent uploads
  data/latest.json                numbers the renderer draws on today's Short
"""
import datetime as dt
import sys

import requests

from common import DATA, access_token, append_csv, parse_iso_duration, read_json, today, write_json

DATA_API = "https://www.googleapis.com/youtube/v3"
ANALYTICS_API = "https://youtubeanalytics.googleapis.com/v2/reports"


def get(url, token, **params):
    r = requests.get(url, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    r.raise_for_status()
    return r.json()


def main():
    token = access_token()
    if not token:
        print("OAuth secrets not set, skipping analytics")
        return
    ch = get(f"{DATA_API}/channels", token, part="snippet,statistics,contentDetails", mine="true")["items"][0]
    stats = ch["statistics"]
    run_date = today().isoformat()
    append_csv(
        DATA / "history" / "channel_daily.csv",
        [{"date": run_date, "subscribers": stats.get("subscriberCount"), "views": stats.get("viewCount"), "videos": stats.get("videoCount")}],
        ["date", "subscribers", "views", "videos"],
    )

    # Daily analytics for the last 56 days (28 shown + 28 to compare against).
    # YouTube finalises data with a 2-3 day delay.
    end = today() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=55)
    rep = get(
        ANALYTICS_API, token, ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
        metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost,likes", dimensions="day", sort="day",
    )
    all_days = [dict(zip([h["name"] for h in rep["columnHeaders"]], row)) for row in rep.get("rows", [])]
    cut = (end - dt.timedelta(days=27)).isoformat()
    days = [d for d in all_days if d["day"] >= cut]
    prev = [d for d in all_days if d["day"] < cut]
    # Keep one row per day in history: rewrite the recent window so late-arriving numbers update.
    hist_path = DATA / "history" / "analytics_daily.csv"
    old = {}
    if hist_path.exists():
        import csv

        with open(hist_path, encoding="utf-8") as f:
            old = {r["day"]: r for r in csv.DictReader(f)}
    for d in all_days:
        old[d["day"]] = d
    fields = ["day", "views", "estimatedMinutesWatched", "subscribersGained", "subscribersLost", "likes"]
    if hist_path.exists():
        hist_path.unlink()
    append_csv(hist_path, [old[k] for k in sorted(old)], fields)

    # Per-video snapshot of recent uploads.
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    items = get(f"{DATA_API}/playlistItems", token, part="contentDetails", playlistId=uploads, maxResults=50).get("items", [])
    ids = [i["contentDetails"]["videoId"] for i in items]
    vids = []
    if ids:
        for v in get(f"{DATA_API}/videos", token, part="snippet,statistics,contentDetails", id=",".join(ids))["items"]:
            vids.append({
                "snapshot_date": run_date, "video_id": v["id"], "title": v["snippet"]["title"],
                "published_at": v["snippet"]["publishedAt"], "seconds": parse_iso_duration(v["contentDetails"]["duration"]),
                "views": v["statistics"].get("viewCount", 0), "likes": v["statistics"].get("likeCount", 0),
                "comments": v["statistics"].get("commentCount", 0),
            })
        append_csv(DATA / "history" / "my_videos.csv", vids, list(vids[0].keys()))

    def total(rows, key):
        return sum(float(r[key]) for r in rows)

    # Latest upload: lifetime stats plus average percentage viewed from the Analytics API.
    latest = None
    if vids:
        newest = max(vids, key=lambda v: v["published_at"])
        recent10 = sorted(vids, key=lambda v: v["published_at"], reverse=True)[:10]
        rank = 1 + sum(1 for v in recent10 if int(v["views"]) > int(newest["views"]))
        avg_pct = None
        try:
            vr = get(ANALYTICS_API, token, ids="channel==MINE", startDate=newest["published_at"][:10],
                     endDate=today().isoformat(), metrics="averageViewPercentage", filters=f"video=={newest['video_id']}")
            if vr.get("rows"):
                avg_pct = round(float(vr["rows"][0][0]), 1)
        except requests.HTTPError:
            pass
        latest = {
            "video_id": newest["video_id"], "title": newest["title"], "published_at": newest["published_at"],
            "views": int(newest["views"]), "likes": int(newest["likes"]), "comments": int(newest["comments"]),
            "avg_pct_viewed": avg_pct, "rank": rank, "rank_of": len(recent10),
        }

    daily_views = [int(d["views"]) for d in days]
    write_json(DATA / "latest.json", {
        "date": run_date,
        "channel_title": ch["snippet"]["title"],
        "subscribers": int(stats.get("subscriberCount", 0)),
        "total_views": int(stats.get("viewCount", 0)),
        "video_count": int(stats.get("videoCount", 0)),
        "views_28d": sum(daily_views),
        "watch_hours_28d": round(sum(float(d["estimatedMinutesWatched"]) for d in days) / 60, 1),
        "subs_gained_28d": sum(int(d["subscribersGained"]) - int(d["subscribersLost"]) for d in days),
        "daily_views": daily_views,
        "likes_28d": int(total(days, "likes")),
        "prev": {  # the 28 days before, for the green/red arrows
            "views_28d": int(total(prev, "views")),
            "watch_hours_28d": round(total(prev, "estimatedMinutesWatched") / 60, 1),
            "subs_gained_28d": int(total(prev, "subscribersGained") - total(prev, "subscribersLost")),
            "likes_28d": int(total(prev, "likes")),
        } if prev else None,
        "latest_video": latest,
        "best_video": max(vids, key=lambda v: int(v["views"]))["title"] if vids else None,
    })
    print(f"Analytics saved: {stats.get('subscriberCount')} subs, {sum(daily_views)} views in 28 days")


if __name__ == "__main__":
    try:
        main()
    except requests.HTTPError as e:
        print(f"Analytics failed: {e} {e.response.text[:500]}", file=sys.stderr)
        sys.exit(1)
