# SPDX-License-Identifier: AGPL-3.0-only
"""Fetch one selected YouTube audio format. Only media bytes go to stdout."""
import json
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests

from .youtube import video_id
# Prefer a single audio track to a multiplexed stream.
FORMAT = "bestaudio[protocol=https]/bestaudio[protocol^=m3u8]/worst[protocol^=m3u8][acodec!=none]/worst[protocol=https][acodec!=none]"
HTTP_CHUNK = 8 * 1024 * 1024


@contextmanager
def media_response(session, url, headers=None):
    for _ in range(6):
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (parts.scheme != "https" or parts.username is not None or parts.password is not None
                or parts.port not in (None, 443) or not host.endswith(".googlevideo.com")):
            raise ValueError("Unexpected YouTube media host")
        with session.get(url, headers=headers, stream=True, allow_redirects=False, timeout=(10, 30)) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            response.raise_for_status()
            yield response
            return
    raise ValueError("Too many media redirects")


def copy_media(session, url, output, byte_range=None):
    headers = {"Range": "bytes=" + byte_range} if byte_range else {}
    with media_response(session, url, headers) as response:
        if byte_range:
            content_range = response.headers.get("Content-Range", "").partition("/")[0]
            if response.status_code != 206 or content_range != "bytes " + byte_range:
                raise ValueError("Incomplete byte range")
        size = 0
        for block in response.iter_content(64 * 1024):
            output.write(block)
            size += len(block)
        if byte_range:
            start, end = map(int, byte_range.split("-"))
            if size != end - start + 1:
                raise ValueError("Incomplete media segment")
        return size


def copy_direct(session, info, output):
    size = info.get("filesize")
    if not size or size <= HTTP_CHUNK:
        received = copy_media(session, info["url"], output)
        if size and size != received:
            raise ValueError("Incomplete audio download")
        return
    # YouTube throttles long uninterrupted HTTP transfers. Each range is
    # checked before the next one is appended to the same decoder input.
    for start in range(0, size, HTTP_CHUNK):
        end = min(start + HTTP_CHUNK, size) - 1
        copy_media(session, info["url"], output, f"{start}-{end}")


def copy_hls(session, url, output, live):
    import m3u8

    next_sequence = None
    last_map = None
    last_new = time.monotonic()
    while True:
        with media_response(session, url) as response:
            manifest = response.raw.read(2 * 1024 * 1024 + 1, decode_content=True)
            if len(manifest) > 2 * 1024 * 1024 or not manifest.startswith(b"#EXTM3U"):
                raise ValueError("Invalid HLS playlist")
            playlist = m3u8.loads(manifest.decode(), uri=response.url)
        if playlist.is_variant or not playlist.target_duration:
            raise ValueError("Expected a YouTube media playlist")
        if next_sequence is None:
            # Join at the live edge, including a segment already available there.
            next_sequence = playlist.media_sequence + (max(len(playlist.segments) - 1, 0) if live else 0)
        if playlist.media_sequence > next_sequence:
            raise ValueError("Missing HLS segments")
        for seq, segment in enumerate(playlist.segments, playlist.media_sequence):
            if seq < next_sequence:
                continue
            if segment.gap_tag or (segment.key and segment.key.method != "NONE"):
                raise ValueError("Unavailable or encrypted media")
            init = segment.init_section
            if init:
                identity = (init.absolute_uri, init.byterange)
                if identity != last_map or segment.discontinuity:
                    copy_media(session, init.absolute_uri, output, explicit_range(init.byterange))
                    last_map = identity
            copy_media(session, segment.absolute_uri, output, explicit_range(segment.byterange))
            output.flush()
            next_sequence = seq + 1
            last_new = time.monotonic()
        if playlist.is_endlist:
            return
        if time.monotonic() - last_new > max(90, 4 * playlist.target_duration):
            raise ValueError("Live playlist stopped advancing")
        time.sleep(min(5, max(1, playlist.target_duration / 2)))


def explicit_range(value):
    if not value:
        return None
    length, sep, offset = value.partition("@")
    if not sep or not offset.isdigit() or not length.isdigit() or int(length) == 0:
        raise ValueError("Unsupported HLS byte range")
    return f"{int(offset)}-{int(offset) + int(length) - 1}"


def fetch(identity, metadata, output):
    from yt_dlp import YoutubeDL

    url = "https://www.youtube.com/watch?v=" + identity
    if video_id(url) != identity:
        raise ValueError("Invalid video")
    options = {"quiet": True, "no_warnings": True, "cachedir": False, "noplaylist": True,
               "logtostderr": True, "socket_timeout": 30, "format": FORMAT, "allowed_extractors": ["youtube"],
               "extractor_args": {"youtube": {"skip": ["dash"]}}}
    with YoutubeDL(options) as extractor:
        info = extractor.extract_info(url, download=False)
    if info.get("id") != identity or info.get("extractor_key") != "Youtube":
        raise ValueError("Unexpected extractor result")
    metadata.write_text(json.dumps({key: info.get(key) for key in ("id", "title", "is_live", "live_status", "duration")}))
    with requests.Session() as session:
        session.headers.update({k: v for k, v in info.get("http_headers", {}).items()
                                if k.lower() in {"user-agent", "accept-language", "referer", "origin"}})
        if info["protocol"] in ("m3u8_native", "m3u8"):
            copy_hls(session, info["url"], output, info.get("is_live"))
        elif info["protocol"] == "https":
            copy_direct(session, info, output)
        else:
            raise ValueError("Unsupported YouTube transport")


if __name__ == "__main__":
    fetch(sys.argv[1], Path(sys.argv[2]), sys.stdout.buffer)
