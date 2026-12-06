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
