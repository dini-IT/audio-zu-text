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


def media_playlist(session, url):
    import m3u8

    with media_response(session, url) as response:
        manifest = response.raw.read(2 * 1024 * 1024 + 1, decode_content=True)
        if len(manifest) > 2 * 1024 * 1024 or not manifest.startswith(b"#EXTM3U"):
            raise ValueError("Invalid HLS playlist")
        return m3u8.loads(manifest.decode(), uri=response.url)


def copy_hls(session, url, output, live, *, finished=None):
    next_sequence = None
    last_map = None
    last_segment = None
    last_new = time.monotonic()
    last_check = last_new
    target = 5
    while True:
        try:
            playlist = media_playlist(session, url)
        except requests.HTTPError as exc:
            if not live or last_segment is None or exc.response.status_code not in (404, 410):
                raise
            # A removed index alone never certifies the end of the recording.
            playlist = None
        if playlist is not None:
            if playlist.is_variant or not (playlist.target_duration or playlist.is_endlist):
                raise ValueError("Expected a YouTube media playlist")
            target = playlist.target_duration or target
            if next_sequence is None:
                next_sequence = playlist.media_sequence + (max(len(playlist.segments) - 1, 0) if live else 0)
            if playlist.media_sequence > next_sequence:
                raise ValueError("Missing HLS segments")
        segments = enumerate(playlist.segments, playlist.media_sequence) if playlist is not None else ()
        for seq, segment in segments:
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
            last_segment = segment
        if playlist is not None and playlist.is_endlist:
            return
        now = time.monotonic()
        if live and finished and last_segment and now - last_new >= max(20, 3 * target) and now - last_check >= 12:
            last_check = now
            if finished(next_sequence - 1, last_segment):
                return
        if now - last_new > max(150, 6 * target):
            raise ValueError("Live playlist stopped advancing without a verified end")
        time.sleep(min(5, max(1, target / 2)))


def explicit_range(value):
    if not value:
        return None
    length, sep, offset = value.partition("@")
    if not sep or not offset.isdigit() or not length.isdigit() or int(length) == 0:
        raise ValueError("Unsupported HLS byte range")
    return f"{int(offset)}-{int(offset) + int(length) - 1}"


def confirmed_end(url, session, sequence, segment):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    # After a broadcast YouTube can keep its final HLS window published without
    # ENDLIST. Confirm the state of this exact video independently of that index.
    options = {"quiet": True, "no_warnings": True, "logtostderr": True, "cachedir": False,
               "socket_timeout": 10, "ignore_no_formats_error": True, "allowed_extractors": ["youtube"],
               "extractor_args": {"youtube": {"skip": ["hls", "dash"]}}}
    try:
        with YoutubeDL(options) as extractor:
            info = extractor.extract_info(url, download=False, process=False)
    except DownloadError:
        return False
    return matches_final_segment(info, video_id(url), session, sequence, segment)


def archive_confirms_tail(info, session, sequence, segment):
    # At the end of a broadcast the HLS URLs can expire before the HLS index
    # gets an ENDLIST. The new audio archive has its own signed segment URLs.
    timestamp = segment.current_program_date_time
    start = info.get("release_timestamp")
    if not timestamp or not start:
        return None
    archive = next((f for f in info.get("formats", ())
                    if f.get("protocol") == "http_dash_segments" and f.get("vcodec") == "none"
                    and f.get("fragments")), None)
    if archive is None:
        return None
    final_url = archive["fragments"][-1].get("url")
    if not final_url:
        return None
    try:
        with media_response(session, final_url, {"Cache-Control": "no-cache"}) as response:
            headers = response.headers
            if not all(headers.get(k, "").isdigit()
                       for k in ("X-Sequence-Num", "X-Head-Seqnum", "X-Head-Time-Millis")):
                return None
            # Both sequence numbers must match the last *received* HLS segment.
            if headers.get("X-Sequence-Num") != str(sequence) or headers.get("X-Head-Seqnum") != str(sequence):
                return False
            archive_end = start + int(headers["X-Head-Time-Millis"]) / 1000
            live_end = timestamp.timestamp() + segment.duration
            return abs(archive_end - live_end) <= max(2, 2 * segment.duration)
    except requests.RequestException:
        return None


def matches_final_segment(info, identity, session, sequence, segment):
    if info.get("id") != identity or info.get("live_status") not in ("was_live", "post_live"):
        return False
    archived = archive_confirms_tail(info, session, sequence, segment)
    if archived is not None:
        return archived
    # A terminal video state alone would accept a stalled or truncated stream.
    delta = None
    timestamp = segment.current_program_date_time
    if timestamp and info.get("release_timestamp") and info.get("duration"):
        expected = info["release_timestamp"] + info["duration"]
        delta = abs(expected - timestamp.timestamp() - segment.duration)
        if delta > max(20, 2 * segment.duration):
            return False
    # Some broadcasts still serve the original HLS segment after the end.
    try:
        with media_response(session, segment.absolute_uri, {"Cache-Control": "no-cache"}) as response:
            head = response.headers.get("X-Head-Seqnum", "")
            if head.isdigit():
                return int(head) == sequence
    except requests.RequestException:
        pass
    return delta is not None and delta <= min(2, segment.duration / 2)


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
            copy_hls(session, info["url"], output, info.get("is_live"),
                     finished=lambda sequence, segment: confirmed_end(url, session, sequence, segment))
        elif info["protocol"] == "https":
            copy_direct(session, info, output)
        else:
            raise ValueError("Unsupported YouTube transport")


if __name__ == "__main__":
    fetch(sys.argv[1], Path(sys.argv[2]), sys.stdout.buffer)
