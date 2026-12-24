"""Bounded, same-origin cache for ESPN team logo PNGs."""
import os
from http.client import HTTPException
from pathlib import Path
import struct
import threading
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

from catalog import BY_KEY
from version import VERSION

MAX_BYTES = 192 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CACHE_AGE = 30 * 86400
FAIL_AGE = 600


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def png_ok(data):
    if not (24 <= len(data) <= MAX_BYTES and data.startswith(PNG_SIGNATURE)
            and data[12:16] == b"IHDR"):
        return False
    w, h = struct.unpack(">II", data[16:24])
    return 0 < w <= 1024 and 0 < h <= 1024


def download_logo(team):
    # Use only our catalog, fixed HTTPS host and known PNG paths; no client URL.
    league, abbr = team["league"].lower(), team["abbr"].lower()
    for variant in ("", "scoreboard/"):
        url = f"https://a.espncdn.com/i/teamlogos/{league}/500/{variant}{abbr}.png"
        request = Request(url, headers={"User-Agent": f"Daylight/{VERSION}", "Accept": "image/png"})
        try:
            with build_opener(NoRedirect()).open(request, timeout=5) as response:
                if response.headers.get_content_type() != "image/png":
                    raise ValueError("Not a PNG")
                data = response.read(MAX_BYTES + 1)
            if not png_ok(data):
                raise ValueError("Invalid or oversized PNG")
            return data
        except HTTPError as exc:
            if exc.code == 404 and not variant:
                continue
            raise
    raise ValueError("Logo not found")



class TeamLogoCache:
    def __init__(self, directory):
        self.directory = Path(directory) / "team-logos"
        self.locks = {key: threading.Lock() for key in BY_KEY}
        self.download_slots = threading.BoundedSemaphore(4)
        self.fail_until = {}

    def get(self, key):
        team = BY_KEY.get(key)
        if team is None:
            return None
        # Each known team has exactly one file: disk footprint is bounded.
        path = self.directory / (key.replace(":", "-") + ".png")
        with self.locks[key]:
            data = None
            try:
                if path.stat().st_size <= MAX_BYTES:
                    cached = path.read_bytes()
                    if png_ok(cached):
                        data = cached
                        if time.time() - path.stat().st_mtime < CACHE_AGE:
                            return data
            except OSError:
                pass
            if time.monotonic() < self.fail_until.get(key, 0):
                return data
            if not self.download_slots.acquire(timeout=5):
                return data
            try:
                logo = download_logo(team)
                # Cache failures must not prevent a valid logo from displaying.
                try:
                    self.directory.mkdir(parents=True, exist_ok=True)
                    temporary = path.with_suffix(".tmp")
                    temporary.write_bytes(logo)
                    os.replace(temporary, path)
                except OSError:
                    pass
                self.fail_until.pop(key, None)
                return logo
            except (OSError, ValueError, HTTPException):
                self.fail_until[key] = time.monotonic() + FAIL_AGE
                return data
            finally:
                self.download_slots.release()
