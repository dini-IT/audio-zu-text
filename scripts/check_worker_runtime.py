#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Check CPU wheels and exercise the native audio decoders used by the worker."""
from importlib.metadata import version
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


for package in ("torch", "torchaudio", "torchcodec"):
    installed = version(package)
    print(f"{package}: {installed}", flush=True)
    if not installed.endswith("+cpu"):
        raise SystemExit(f"{package} must use the CPU wheel, got {installed}")

import torch
import torchaudio
import torchcodec
from torchcodec.decoders import AudioDecoder
from faster_whisper.audio import decode_audio

if torch.version.cuda is not None:
    raise SystemExit("The CPU worker must not depend on CUDA")
if torch.__version__.split("+")[0] != torchaudio.__version__.split("+")[0]:
    raise SystemExit("Torch and Torchaudio versions must match")
print("CPU worker runtime: native imports OK", flush=True)

# Decode real WAV and MP3 bytes so an OS/FFmpeg change cannot pass on imports alone.
# The synthetic tone needs neither model downloads nor user recordings.
with TemporaryDirectory() as temporary:
    for extension in ('wav', 'mp3'):
        audio = Path(temporary) / ('tone.' + extension)
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:duration=1', '-ar', '16000', '-ac', '1',
                        str(audio)], check=True)
        decoded = AudioDecoder(str(audio), sample_rate=16000, num_channels=1).get_all_samples()
        if decoded.sample_rate != 16000 or decoded.data.shape != (1, 16000):
            raise SystemExit(f'TorchCodec failed to decode the {extension} sample')
        if not torch.isfinite(decoded.data).all() or decoded.data.abs().max() < 0.01:
            raise SystemExit(f'TorchCodec returned invalid samples for {extension}')
        whisper_audio = decode_audio(str(audio), sampling_rate=16000)
        if whisper_audio.shape != (16000,) or abs(whisper_audio).max() < 0.01:
            raise SystemExit(f'faster-whisper failed to decode the {extension} sample')
        print(f'CPU worker runtime: {extension} decoding OK (TorchCodec and faster-whisper)', flush=True)
