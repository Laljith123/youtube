"""Write reports/latest.md: your growth plus what the reference channel is doing."""
import csv

from common import DATA, ROOT, read_json, today

lines = [f"# Daily report, {today().isoformat()}", ""]
s = read_json(DATA / "latest.json", None)
if s:
    lines += ["## My channel", "",
              f"- Subscribers: {s['subscribers']:,}", f"- Views, last 28 days: {s['views_28d']:,}",
              f"- Watch hours, last 28 days: {s['watch_hours_28d']}", f"- Net new subscribers, last 28 days: {s['subs_gained_28d']}",
              f"- Best recent video: {s.get('best_video')}", ""]
up = DATA / "uploads.csv"
if up.exists():
    rows = list(csv.DictReader(open(up, encoding="utf-8")))[-7:]
    lines += ["## Last uploads", ""] + [f"- Day {r['day']} ({r['date']}): {r['url']}" for r in rows] + [""]
ins = read_json(DATA / "reference" / "insights.json", None)
if ins:
    lines += [f"## Reference channel {ins['channel']}", "",
              f"- Public videos seen: {ins['videos_seen']}",
              (f"- Best length: about {b} to {b + 5} seconds" if (b := ins.get("best_length_bucket_seconds")) is not None
               else "- Best length: not enough Shorts to tell"),
              (f"- Best posting hour: {ins['best_publish_hour_utc']}:00 UTC" if ins.get("best_publish_hour_utc") is not None
               else "- Best posting hour: unknown"),
              "- Newest titles: " + "; ".join(ins["newest_titles"]), ""]
(ROOT / "reports").mkdir(exist_ok=True)
(ROOT / "reports" / "latest.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
