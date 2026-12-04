#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Fail the worker build when CPU wheels or their native imports are incompatible."""
from importlib.metadata import version


for package in ("torch", "torchaudio", "torchcodec"):
    installed = version(package)
    print(f"{package}: {installed}", flush=True)
    if not installed.endswith("+cpu"):
        raise SystemExit(f"{package} must use the CPU wheel, got {installed}")

import torch
import torchaudio
import torchcodec
from torchcodec.decoders import AudioDecoder

if torch.version.cuda is not None:
    raise SystemExit("The CPU worker must not depend on CUDA")
if torch.__version__.split("+")[0] != torchaudio.__version__.split("+")[0]:
    raise SystemExit("Torch and Torchaudio versions must match")
print("CPU worker runtime: native imports OK", flush=True)
