"""Run once on your own computer to get YT_REFRESH_TOKEN.

  pip install google-auth-oauthlib
  python scripts/get_refresh_token.py path/to/client_secret.json

Sign in with the Google account that owns your channel and pick the channel.
Copy the printed values into GitHub > Settings > Secrets and variables > Actions.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
info = json.load(open(sys.argv[1]))
info = info.get("installed") or info.get("web")
print("\nAdd these as repository secrets:\n")
print("YT_CLIENT_ID     =", info["client_id"])
print("YT_CLIENT_SECRET =", info["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
