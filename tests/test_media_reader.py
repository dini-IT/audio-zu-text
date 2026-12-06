# SPDX-License-Identifier: AGPL-3.0-only
import io
import struct
import wave

import pytest

from app.storage import probe_audio, write_inference_wav


def test_manifest_is_rejected_on_upload_and_worker_retry(tmp_path):
    source = tmp_path / "original.mp4"
    source.write_text('<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" '
                      'mediaPresentationDuration="PT1S"><Period/></MPD>')
    with pytest.raises(ValueError):
        probe_audio(source)
    with pytest.raises(ValueError):
        write_inference_wav(source, tmp_path / "retry.wav")


def test_only_samples_are_passed_to_inference(tmp_path, audio_bytes):
    source = tmp_path / "original.wav"
    result = tmp_path / "inference.wav"
    # A legitimate extra RIFF chunk must not reach noScribe.
    extra = b"JUNK" + struct.pack("<I", 8) + b"metadata"
    source.write_bytes(audio_bytes[:4] + struct.pack("<I", len(audio_bytes) - 8 + len(extra))
                       + audio_bytes[8:12] + extra + audio_bytes[12:])
    assert probe_audio(source) == pytest.approx(1)
    write_inference_wav(source, result)
    content = result.read_bytes()
    assert content[:4] == b"RIFF" and content[8:16] == b"WAVEfmt " and content[36:40] == b"data"
    assert b"metadata" not in content
    with wave.open(io.BytesIO(content)) as audio:
        assert (audio.getnframes(), audio.getframerate(), audio.getsampwidth(), audio.getnchannels()) == (16000, 16000, 2, 1)
