"""Claude Voice — Voice interface for Claude Code.

Record from mic or pass audio files, transcribe via Groq Whisper,
and send the transcription to Claude Code for processing.
"""

import argparse
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import numpy as np
import requests
import sounddevice as sd
import soundfile as sf
from dotenv import load_dotenv

GROQ_TRANSCRIPTION_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3-turbo"
SUPPORTED_FORMATS = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".webm", ".mp4"}
SAMPLE_RATE = 16000
CHANNELS = 1


def get_api_key():
    load_dotenv()
    key = os.getenv("GROQ_API_KEY")
    if not key:
        print("Error: GROQ_API_KEY not set. Add it to .env or export it.", file=sys.stderr)
        sys.exit(1)
    return key


def list_devices():
    """Print available audio input devices and exit."""
    devices = sd.query_devices()
    print("Available input devices:\n")
    for i, dev in enumerate(devices):
        if dev["max_input_channels"] > 0:
            default = " (default)" if i == sd.default.device[0] else ""
            print(f"  {i}: {dev['name']} ({dev['max_input_channels']}ch, {int(dev['default_samplerate'])}Hz){default}")
    print(f"\nUse --device <id> to select a device.")


def record_mic(device=None):
    """Record from microphone until Enter is pressed. Returns audio as numpy array."""
    chunks = []

    def callback(indata, frames, time_info, status):
        if status:
            print(f"  [{status}]", file=sys.stderr)
        chunks.append(indata.copy())

    if device is not None:
        dev_info = sd.query_devices(device)
        print(f"Using device {device}: {dev_info['name']}")

    print("Recording... press Enter to stop.")
    stream = sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="float32",
        device=device,
        callback=callback,
    )
    stream.start()

    try:
        input()
    except EOFError:
        pass

    stream.stop()
    stream.close()

    if not chunks:
        print("No audio captured.", file=sys.stderr)
        sys.exit(1)

    audio = np.concatenate(chunks, axis=0)
    duration = len(audio) / SAMPLE_RATE
    print(f"Captured {duration:.1f}s of audio.")
    return audio


def save_wav(audio, path):
    """Save numpy audio array to WAV file."""
    sf.write(path, audio, SAMPLE_RATE, subtype="PCM_16")


def transcribe(file_path, api_key, lang="es"):
    """Send audio file to Groq Whisper API and return transcription text."""
    with open(file_path, "rb") as f:
        resp = requests.post(
            GROQ_TRANSCRIPTION_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (Path(file_path).name, f)},
            data={"model": GROQ_MODEL, "language": lang},
            timeout=60,
        )

    if resp.status_code != 200:
        print(f"Groq API error ({resp.status_code}): {resp.text}", file=sys.stderr)
        sys.exit(1)

    return resp.json()["text"]


def send_to_claude(text, continue_session=False, cwd=None):
    """Execute claude -p with the transcribed text and stream output."""
    cmd = ["claude"]
    if continue_session:
        cmd.append("--continue")
    cmd.extend(["-p", text])

    proc = subprocess.run(cmd, cwd=cwd)
    return proc.returncode


def copy_to_clipboard(text):
    """Copy text to system clipboard."""
    if sys.platform == "win32":
        subprocess.run(["clip"], input=text.encode("utf-16le"), check=True)
    elif sys.platform == "darwin":
        subprocess.run(["pbcopy"], input=text.encode(), check=True)
    else:
        subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode(), check=True)
    print("Transcription copied to clipboard.")


def build_parser():
    parser = argparse.ArgumentParser(
        description="Voice interface for Claude Code. Record or pass audio, transcribe, and send to Claude.",
    )
    parser.add_argument(
        "file",
        nargs="?",
        help="Audio file to transcribe (mp3, wav, ogg, m4a, flac, webm, mp4). Omit to record from mic.",
    )
    parser.add_argument(
        "-t", "--transcribe-only",
        action="store_true",
        help="Only transcribe, don't send to Claude.",
    )
    parser.add_argument(
        "-c", "--clipboard",
        action="store_true",
        help="Copy transcription to clipboard instead of sending to Claude.",
    )
    parser.add_argument(
        "--continue",
        dest="continue_session",
        action="store_true",
        help="Continue the last Claude conversation.",
    )
    parser.add_argument(
        "--cwd",
        help="Working directory for Claude Code.",
    )
    parser.add_argument(
        "--lang",
        default="es",
        help="Language code for transcription (default: es).",
    )
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="List available audio input devices and exit.",
    )
    parser.add_argument(
        "--device",
        type=int,
        default=None,
        help="Audio input device index (see --list-devices).",
    )
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    api_key = get_api_key()
    tmp_file = None

    if args.list_devices:
        list_devices()
        sys.exit(0)

    try:
        if args.file:
            audio_path = Path(args.file)
            if not audio_path.exists():
                print(f"File not found: {audio_path}", file=sys.stderr)
                sys.exit(1)
            if audio_path.suffix.lower() not in SUPPORTED_FORMATS:
                print(f"Unsupported format: {audio_path.suffix}. Supported: {', '.join(sorted(SUPPORTED_FORMATS))}", file=sys.stderr)
                sys.exit(1)
            file_to_transcribe = str(audio_path)
        else:
            audio = record_mic(device=args.device)
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp_file = tmp.name
            tmp.close()
            save_wav(audio, tmp_file)
            file_to_transcribe = tmp_file

        print("Transcribing...")
        text = transcribe(file_to_transcribe, api_key, lang=args.lang)
        print(f"\n--- Transcription ---\n{text}\n---\n")

        if args.clipboard:
            copy_to_clipboard(text)
        elif not args.transcribe_only:
            send_to_claude(text, continue_session=args.continue_session, cwd=args.cwd)

    finally:
        if tmp_file and os.path.exists(tmp_file):
            os.unlink(tmp_file)


if __name__ == "__main__":
    main()
