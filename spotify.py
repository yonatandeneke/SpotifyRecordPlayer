import os
import threading

import spotipy
from spotipy.oauth2 import CacheFileHandler, SpotifyOAuth
from dotenv import load_dotenv

load_dotenv()

scope = (
    "user-read-playback-state "
    "user-modify-playback-state "
    "user-read-currently-playing"
)

cache_handler = CacheFileHandler(
    cache_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache")
)
auth_manager = SpotifyOAuth(
    client_id=os.getenv("CLIENT_ID"),
    client_secret=os.getenv("CLIENT_SECRET"),
    redirect_uri=os.getenv("REDIRECT_URI"),
    scope=scope,
    cache_handler=cache_handler,
)

sp = spotipy.Spotify(auth_manager=auth_manager)

api_lock = threading.Lock()

def ensure_authenticated(allow_interactive=True):
    """Validate the cached token, refreshing it if needed.

    In unattended mode (systemd) pass allow_interactive=False so a missing or
    revoked token gives a clear error instead of trying to open a browser and
    waiting on the callback port forever.
    """
    with api_lock:
        token_info = cache_handler.get_cached_token()
        if token_info is None:
            if not allow_interactive:
                raise RuntimeError(
                    "No cached Spotify token. Run 'python login.py' on the Pi first."
                )
            return auth_manager.get_access_token(as_dict=False)

        try:
            token_info = auth_manager.validate_token(token_info)
            if token_info is None:
                raise ValueError("cached token has the wrong scopes")
            return token_info["access_token"]
        except Exception as exc:
            # A revoked refresh token can't recover on its own. Remove the
            # stale cache so the next interactive login starts clean.
            if os.path.exists(cache_handler.cache_path):
                os.remove(cache_handler.cache_path)
            if not allow_interactive:
                raise RuntimeError(
                    f"Cached Spotify token is no longer valid ({exc}). "
                    "Run 'python login.py' on the Pi again."
                ) from exc
            return auth_manager.get_access_token(as_dict=False)

def get_current_track():
    with api_lock:
        current = sp.current_playback()
    if current and current["item"]:
        track = current["item"]
        print("Now playing:", track["name"])
        print("Artist:", track["artists"][0]["name"])
        print("Album:", track["album"]["name"])
        print("Is playing:", current["is_playing"])
    else:
        print("Nothing is currently playing.")

def get_disc_image():
    with api_lock:
        current = sp.current_playback()
    if current and current["item"]:
        track = current["item"]
        images = track["album"]["images"]
        if images:
            return images[0]["url"]
    return None

def isPlaying():
    with api_lock:
        playback = sp.current_playback()
    return playback and playback['is_playing']

def isConnected():
    with api_lock:
        devices = sp.devices()
    if devices['devices']:
        active = [d for d in devices['devices'] if d['is_active']]
        return active
    return False

def play():
    with api_lock:
        sp.start_playback()
    print("Playback started")

def pause():
    with api_lock:
        sp.pause_playback()
    print("Playback paused")

def skip_next():
    with api_lock:
        sp.next_track()
    print("Skipped to next track")

def skip_previous():
    with api_lock:
        sp.previous_track()
    print("Went to previous track")