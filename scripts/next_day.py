"""Print today's day number, or nothing if today's video already went out."""
import sys

from common import load_state, save_state, today

state = load_state()
if "--commit" in sys.argv:
    state["day"] += 1
    state["last_upload_date"] = today().isoformat()
    save_state(state)
elif state.get("last_upload_date") != today().isoformat():
    print(state["day"] + 1)
