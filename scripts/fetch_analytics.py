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


def fallback_summary(stats, vids):
    """Last-28-day numbers from the Data API history in this repo, when the Analytics API is unavailable.

    Views and subscribers: change versus the channel_daily.csv row closest to 28 days ago (or the
    first row we have). Likes: sum over the recent uploads. Watch time isn't in the Data API, so it
    is None (shown as a dash) unless the channel has no views at all, in which case it is truly 0.
    """
    import csv

    path = DATA / "history" / "channel_daily.csv"
    rows = list(csv.DictReader(open(path, encoding="utf-8"))) if path.exists() else []
    since = (today() - dt.timedelta(days=28)).isoformat()
    base = next((r for r in rows if r["date"] >= since), rows[0] if rows else None)
    views, subs = int(stats.get("viewCount", 0)), int(stats.get("subscriberCount", 0))
    bv = int(base["views"] or 0) if base else 0
    bs = int(base["subscribers"] or 0) if base else 0
    if base and base["date"] == today().isoformat() and len(rows) == 1:
        bv = bs = 0  # first ever run: everything so far counts
    return {
        "views_28d": max(0, views - bv),
        "watch_hours_28d": 0 if views == 0 else None,
        "subs_gained_28d": subs - bs,
        "likes_28d": sum(int(v["likes"]) for v in vids),
    }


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
    analytics_ok = True
    try:
        rep = get(
            ANALYTICS_API, token, ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
            metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost,likes", dimensions="day", sort="day",
        )
        all_days = [dict(zip([h["name"] for h in rep["columnHeaders"]], row)) for row in rep.get("rows", [])]
    except requests.HTTPError as e:
        # Fall back to Data API numbers only (still real); log why.
        print(f"::warning::YouTube Analytics API failed, using Data API stats only: {e} {e.response.text[:400]}", file=sys.stderr)
        analytics_ok = False
        all_days = []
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
    try:
        items = get(f"{DATA_API}/playlistItems", token, part="contentDetails", playlistId=uploads, maxResults=50).get("items", [])
    except requests.HTTPError as e:
        if e.response.status_code != 404:  # a brand-new channel has no uploads playlist yet
            raise
        items = []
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
    summary = {
        "views_28d": sum(daily_views),
        "watch_hours_28d": round(sum(float(d["estimatedMinutesWatched"]) for d in days) / 60, 1),
        "subs_gained_28d": sum(int(d["subscribersGained"]) - int(d["subscribersLost"]) for d in days),
        "likes_28d": int(total(days, "likes")),
    }
    if not analytics_ok:
        summary = fallback_summary(stats, vids)
    write_json(DATA / "latest.json", {
        "analytics_api": analytics_ok,
        "date": run_date,
        "channel_title": ch["snippet"]["title"],
        "subscribers": int(stats.get("subscriberCount", 0)),
        "total_views": int(stats.get("viewCount", 0)),
        "video_count": int(stats.get("videoCount", 0)),
        **summary,
        "daily_views": daily_views,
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
