"""One-time Spotify login for the device.

Run this before starting the UI (especially on a headless Raspberry Pi):

    python login.py

It prints an authorization URL. Open that URL in any browser, approve the app,
then copy the resulting http://127.0.0.1:4000/callback?code=... URL from the
browser's address bar and paste it here. The browser will show "connection
refused" - that's expected, the code in the URL is all we need.

Use `python login.py --browser` if a browser is available on this machine, or
`python login.py --force` to replace an existing/stale token.
"""

import os
import sys

import spotify

args = sys.argv[1:]
spotify.auth_manager.open_browser = "--browser" in args

if "--force" in args and os.path.exists(spotify.cache_handler.cache_path):
    os.remove(spotify.cache_handler.cache_path)

try:
    spotify.ensure_authenticated(allow_interactive=True)
except Exception as exc:
    raise SystemExit(f"Spotify login failed: {exc}")

print(f"Spotify token saved to {spotify.cache_handler.cache_path}")
