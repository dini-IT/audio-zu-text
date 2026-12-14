# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the production noScribe subprocess with one and two speakers."""
import argparse
import platform
import re
import subprocess
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from huggingface_hub import snapshot_download

from app.noscribe import command_for, transcript_text
from app.prepare_models import ensure_model, prepare_config
from app.transcription_models import MODEL_REPOSITORIES

SAMPLE = Path(__file__).resolve().parents[1] / "app/static/sample/sonntag.m4a"


def synthesize_dialogue(destination):
    # Two fixed voices and a pause give the diarizer a real change of speaker.
    first = "Welcome to our library. Today we have a new collection of books for children. Please visit us in the morning."
    second = "Thank you for the invitation. I will take the train to the city after breakfast. See you tomorrow."
    subprocess.run([
        "ffmpeg", "-v", "error",
        "-f", "lavfi", "-i", f"flite=text='{first}':voice=slt",
        "-f", "lavfi", "-i", f"flite=text='{second}':voice=rms",
        "-filter_complex", "[0:a]apad=pad_dur=1.5[a];[a][1:a]concat=n=2:v=0:a=1",
        "-ar", "16000", str(destination),
    ], check=True, timeout=30)


def check_sample(audio, model, language, words, expected_speakers):
    with TemporaryDirectory() as work:
        output = Path(work) / "transcript.html"
        job = SimpleNamespace(language=language, speakers="auto", model=model, lease_token=uuid.uuid4())
        run = subprocess.run(command_for(job, audio, output), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, timeout=600)
        if run.returncode or "Transcription completed successfully!" not in run.stdout or not output.is_file():
            raise RuntimeError(f"Sample transcription failed:\n{run.stdout[-3000:]}")
        text = transcript_text(output)
        labels = sorted(set(re.findall(r"\bS\d{2}\b", text)))
        if len(labels) != expected_speakers or not all(word in text.lower() for word in words):
            raise RuntimeError(f"Expected spoken words and {expected_speakers} speakers:\n{text[:700]}")
        print(f"{audio.name} transcription OK, speakers {labels}, {len(text)} characters")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=MODEL_REPOSITORIES, default="small")
    args = parser.parse_args()
    print(f"CPU {platform.machine()}, model {args.model}, speaker detection auto", flush=True)
    directory = prepare_config() / "whisper_models" / args.model
    ensure_model(directory, MODEL_REPOSITORIES[args.model], snapshot_download)
    check_sample(SAMPLE, args.model, "de", ("sonntag", "predigt", "kaffee"), 1)
    with TemporaryDirectory() as work:
        dialogue = Path(work) / "dialogue.wav"
        synthesize_dialogue(dialogue)
        check_sample(dialogue, args.model, "en", ("library", "train"), 2)


if __name__ == "__main__":
    main()
