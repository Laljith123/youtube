# Daily YouTube Shorts bot

A GitHub Actions workflow that, every day at 7:30 AM IST:

1. **Checks @CNZ_BLAZE's public uploads** (titles, lengths, posting times, views) and works out which length and hour do best. It only reads public numbers; nothing of theirs is downloaded or re-uploaded.
2. **Pulls your real channel analytics** (YouTube Data API + YouTube Analytics API) and saves the history as CSV in `data/history/`.
3. **Renders the Short** in the reference format: a dark phone-style analytics dashboard (subscribers, last-28-day views, watch time, subs, likes with green/red arrows vs the 28 days before, and the latest video's stats) that scrolls slowly, with a red "Try this audio 😱" caption. Every number is your own real data (`scripts/render_short.py`). Music is original. Videos are 9 seconds long (`seconds` in `config.yml`; remove it to follow the reference channel's best-performing length instead).
4. **Uploads it** to your channel with the YouTube Data API (OAuth), logs it in `data/uploads.csv` and commits a still of each day to `data/renders/`.
5. Writes `reports/latest.md` with your growth and what the reference channel is doing.

## Why it doesn't copy the reference channel

Re-uploading someone else's Shorts, or a file containing a commercial song like *Golden Brown*, gets caught by Content ID: the video is claimed or blocked and repeat cases bring copyright strikes (three strikes and the channel is deleted). Trending songs are only licensed when you add them inside the YouTube app, and the API can't attach them. So this bot makes original videos in the same "growth proof" style, with your own real numbers and original or royalty-free music.

## Setup (once)

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and enable **YouTube Data API v3** and **YouTube Analytics API**.
2. **API key:** APIs & Services > Credentials > Create credentials > API key.
3. **OAuth client:** set up the OAuth consent screen (External), add yourself as a user, then set the publishing status to **In production** (in Testing mode the refresh token expires after 7 days). Create credentials > OAuth client ID > **Desktop app**, and download the JSON.
4. **Refresh token**, on your own computer:
   ```
   pip install google-auth-oauthlib
   python scripts/get_refresh_token.py client_secret.json
   ```
   Sign in with the account that owns the channel and choose the channel.
5. In this repo: Settings > Secrets and variables > Actions, add `YT_API_KEY`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
6. Actions tab > **Daily Short** > Run workflow with **dry run** ticked. Download the `day-1-short` artifact and check the video.
7. Run it again without dry run (or wait for the schedule). Each day after that it posts on its own.

## Changing things

- Titles, description, tags, privacy, video length: `config.yml`.
- Music: drop royalty-free tracks you have the rights to (for example from YouTube Studio > Audio Library) into `assets/music/`. One is picked per day. With the folder empty, an original track is generated.
- Time of day: the `cron` line in `.github/workflows/daily-short.yml` (UTC).
- Day counter: `data/state.json`.

## Files

| Path | What |
|---|---|
| `data/history/channel_daily.csv` | your subscribers, views and video count, one row per day |
| `data/history/analytics_daily.csv` | per-day views, watch minutes, subs gained and lost |
| `data/history/my_videos.csv` | per-video views snapshot each day |
| `data/reference/` | the reference channel's public numbers and insights |
| `data/uploads.csv` | every video the bot posted |
| `data/renders/` | a still of each day's video |
