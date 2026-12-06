# SPDX-License-Identifier: AGPL-3.0-only
import io
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app import youtube_transport as transport

HOST = "https://media.googlevideo.com/"


def test_follows_sliding_playlist_to_end_once_per_segment(monkeypatch):
    playlists = iter([
        "#EXT-X-MEDIA-SEQUENCE:10\n#EXTINF:2,\na\n#EXTINF:2,\nb\n",
        "#EXT-X-MEDIA-SEQUENCE:11\n#EXTINF:2,\nb\n#EXTINF:2,\nc\n#EXT-X-ENDLIST\n",
    ])

    @contextmanager
    def response(session, url):
        text = "#EXTM3U\n#EXT-X-TARGETDURATION:2\n" + next(playlists)
        yield SimpleNamespace(url=HOST + "playlist", raw=SimpleNamespace(read=lambda *a, **kw: text.encode()))

    monkeypatch.setattr(transport, "media_response", response)
    monkeypatch.setattr(transport.time, "sleep", lambda _: None)
    monkeypatch.setattr(transport, "copy_media", lambda s, url, out, r: out.write(url.encode()[-1:]))
    out = io.BytesIO()
    transport.copy_hls(None, HOST + "playlist", out, live=True)
    assert out.getvalue() == b"bc"


def test_media_transport_validates_each_redirect():
    class Session:
        @contextmanager
        def get(self, url, **kwargs):
            assert url == HOST and not kwargs["allow_redirects"]
            yield SimpleNamespace(is_redirect=True, headers={"Location": "https://example.org/other"})

    with pytest.raises(ValueError, match="media host"), transport.media_response(Session(), HOST):
        pytest.fail("Unexpected redirect accepted")


def test_direct_download_requests_contiguous_ranges(monkeypatch):
    requests = []
    monkeypatch.setattr(transport, "HTTP_CHUNK", 4)
    monkeypatch.setattr(transport, "copy_media", lambda session, url, out, part: requests.append(part))
    transport.copy_direct(None, {"filesize": 9, "url": HOST}, io.BytesIO())
    assert requests == ["0-3", "4-7", "8-8"]


def test_skipped_live_segment_fails_instead_of_publishing_partial_audio(monkeypatch):
    sequences = iter([4, 6])

    @contextmanager
    def response(session, url):
        text = f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:{next(sequences)}\n#EXTINF:2,\na\n"
        yield SimpleNamespace(url=HOST + "playlist", raw=SimpleNamespace(read=lambda *a, **kw: text.encode()))

    monkeypatch.setattr(transport, "media_response", response)
    monkeypatch.setattr(transport.time, "sleep", lambda _: None)
    monkeypatch.setattr(transport, "copy_media", lambda *args: 1)
    with pytest.raises(ValueError, match="Missing HLS segments"):
        transport.copy_hls(None, HOST + "playlist", io.BytesIO(), live=True)


def test_finished_broadcast_with_frozen_playlist(monkeypatch):
    # YouTube can keep serving its last window with no EXT-X-ENDLIST.
    playlist = (b"#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXT-X-MEDIA-SEQUENCE:18\n"
                b"#EXT-X-PROGRAM-DATE-TIME:2026-12-06T16:00:00Z\n#EXTINF:5,\naudio\n")
    @contextmanager
    def response(session, url):
        yield SimpleNamespace(url=HOST + "playlist", raw=SimpleNamespace(read=lambda *a, **kw: playlist))
    now = [0]
    monkeypatch.setattr(transport, "media_response", response)
    monkeypatch.setattr(transport.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(transport.time, "sleep", lambda n: now.__setitem__(0, now[0] + n))
    monkeypatch.setattr(transport, "copy_media", lambda session, url, out, part: out.write(b"sample"))
    out = io.BytesIO()
    terminal_checks = []
    def finished(seq, seg):
        terminal_checks.append(seq)
        return len(terminal_checks) == 2
    transport.copy_hls(None, HOST + "playlist", out, live=True, finished=finished)
    assert terminal_checks == [18, 18] and out.getvalue() == b"sample"


@pytest.mark.parametrize(("status", "head", "duration", "expected"), [
    ("is_live", "18", 5, False), ("post_live", "18", 5, True),
    ("was_live", "19", 5, False), ("was_live", "", 5, True),
    ("was_live", "", 12, False), ("was_live", "18", 120, False),
])
def test_only_confirmed_complete_live_tail_is_accepted(monkeypatch, status, head, duration, expected):
    from datetime import datetime, timezone

    @contextmanager
    def response(session, url, headers):
        yield SimpleNamespace(headers={"X-Head-Seqnum": head})
    monkeypatch.setattr(transport, "media_response", response)
    info = {"id": "test", "live_status": status, "release_timestamp": 1000, "duration": duration}
    segment = SimpleNamespace(absolute_uri=HOST + "segment", duration=5,
                              current_program_date_time=datetime.fromtimestamp(1000, timezone.utc))
    assert transport.matches_final_segment(info, "test", None, 18, segment) == expected


@pytest.mark.parametrize(("seq", "head", "millis", "expected"), [
    ("898", "898", "4488017", True),
    ("897", "898", "4488017", False),
    ("898", "899", "4488017", False),
    ("898", "898", "4400017", False),
])
def test_final_archive_confirms_sequence_and_time(monkeypatch, seq, head, millis, expected):
    from datetime import datetime, timezone

    @contextmanager
    def response(session, url, headers):
        assert url == HOST + "archive-final"
        yield SimpleNamespace(headers={"X-Sequence-Num": seq, "X-Head-Seqnum": head, "X-Head-Time-Millis": millis})

    monkeypatch.setattr(transport, "media_response", response)
    archive = {"protocol": "http_dash_segments", "vcodec": "none", "fragments": [{"url": HOST + "archive-final"}]}
    info = {"id": "test", "release_timestamp": 1000, "duration": 4498, "live_status": "post_live", "formats": [archive]}
    segment = SimpleNamespace(current_program_date_time=datetime.fromtimestamp(5482.291, timezone.utc), duration=4.938)
    assert transport.matches_final_segment(info, "test", None, 898, segment) == expected
