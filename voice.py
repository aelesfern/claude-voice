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
import time
from datetime import datetime
from enum import Enum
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


class TranscriptionError(Exception):
    pass


def get_api_key():
    load_dotenv()
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise ValueError("GROQ_API_KEY not set. Add it to .env or export it.")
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
        raise TranscriptionError(f"Groq API error ({resp.status_code}): {resp.text}")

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


# ---------------------------------------------------------------------------
# Daemon mode (push-to-talk)
# ---------------------------------------------------------------------------

class DaemonState(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"
    PASTING = "pasting"


PTT_KEY_MAP = {
    "rctrl": ("Key.ctrl_r", 0xA3),
    "ralt": ("Key.alt_r", 0xA5),
    "scroll_lock": ("Key.scroll_lock", 0x91),
    "pause": ("Key.pause", 0x13),
}

PTT_KEY_LABELS = {
    "rctrl": "Right Ctrl",
    "ralt": "Right Alt",
    "scroll_lock": "Scroll Lock",
    "pause": "Pause",
}


def print_status(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")


def resolve_ptt_key(key_name):
    """Map CLI key name to pynput Key object."""
    from pynput.keyboard import Key

    mapping = {
        "rctrl": Key.ctrl_r,
        "ralt": Key.alt_r,
        "scroll_lock": Key.scroll_lock,
        "pause": Key.pause,
    }
    return mapping[key_name]


def _transcribe_and_paste(chunks, api_key, lang, state, lock, controller, auto_enter):
    """Worker: audio → WAV → Groq → clipboard → paste → enter."""
    tmp_path = None
    try:
        audio = np.concatenate(chunks, axis=0)
        duration = len(audio) / SAMPLE_RATE

        if duration < 0.3:
            print_status("Too short, skipped.")
            return

        print_status(f"Transcribing... ({duration:.1f}s audio)")

        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp_path = tmp.name
        tmp.close()
        save_wav(audio, tmp_path)

        text = transcribe(tmp_path, api_key, lang=lang)

        if not text or not text.strip():
            print_status("Empty transcription, skipped.")
            return

        print_status(f"> {text}")

        with lock:
            state["current"] = DaemonState.PASTING

        copy_to_clipboard(text)
        time.sleep(0.05)

        from pynput.keyboard import Key as PKey
        controller.press(PKey.ctrl_l)
        controller.tap("v")
        controller.release(PKey.ctrl_l)

        if auto_enter:
            time.sleep(0.05)
            controller.tap(PKey.enter)
            print_status("Pasted + Enter")
        else:
            print_status("Pasted (no Enter)")

    except TranscriptionError as e:
        print_status(f"Transcription error: {e}")
    except Exception as e:
        print_status(f"Error: {e}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        with lock:
            state["current"] = DaemonState.IDLE
        print_status("Ready")


def daemon_mode(api_key, lang, device, ptt_key_name, auto_enter):
    """Run persistent push-to-talk loop."""
    from pynput import keyboard

    ptt_key = resolve_ptt_key(ptt_key_name)
    ptt_vk = PTT_KEY_MAP[ptt_key_name][1]
    controller = keyboard.Controller()

    state = {"current": DaemonState.IDLE}
    lock = threading.Lock()
    shutdown_event = threading.Event()
    audio_chunks = []
    stream_ref = {"stream": None}

    dev_label = "default" if device is None else str(device)
    if device is not None:
        dev_info = sd.query_devices(device)
        dev_label = f"{device}: {dev_info['name']}"

    print("Claude Voice Daemon")
    print(f"  PTT key:  {PTT_KEY_LABELS[ptt_key_name]}")
    print(f"  Language: {lang}")
    print(f"  Device:   {dev_label}")
    print(f"  Press Ctrl+C to quit.\n")
    print_status("Ready")

    def audio_callback(indata, frames, time_info, status):
        if status:
            print(f"  [{status}]", file=sys.stderr)
        audio_chunks.append(indata.copy())

    def on_press(key):
        if shutdown_event.is_set():
            return False
        try:
            if key != ptt_key:
                return
        except AttributeError:
            return

        with lock:
            if state["current"] != DaemonState.IDLE:
                return
            state["current"] = DaemonState.RECORDING

        audio_chunks.clear()
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="float32",
            device=device,
            callback=audio_callback,
        )
        stream.start()
        stream_ref["stream"] = stream
        print_status("Recording...")

    def on_release(key):
        if shutdown_event.is_set():
            return False
        try:
            if key != ptt_key:
                return
        except AttributeError:
            return

        with lock:
            if state["current"] != DaemonState.RECORDING:
                return
            state["current"] = DaemonState.TRANSCRIBING

        stream = stream_ref["stream"]
        if stream:
            stream.stop()
            stream.close()
            stream_ref["stream"] = None

        chunks_copy = list(audio_chunks)
        audio_chunks.clear()

        worker = threading.Thread(
            target=_transcribe_and_paste,
            args=(chunks_copy, api_key, lang, state, lock, controller, auto_enter),
            daemon=True,
        )
        worker.start()

    def win32_event_filter(msg, data):
        if data.vkCode == ptt_vk:
            listener._suppress = True
        else:
            listener._suppress = False
        return True

    listener_kwargs = {
        "on_press": on_press,
        "on_release": on_release,
    }
    if sys.platform == "win32":
        listener_kwargs["win32_event_filter"] = win32_event_filter

    listener = keyboard.Listener(**listener_kwargs)
    listener.start()

    try:
        while not shutdown_event.is_set():
            shutdown_event.wait(timeout=0.5)
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        shutdown_event.set()
        stream = stream_ref["stream"]
        if stream:
            stream.stop()
            stream.close()
        listener.stop()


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
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Run in persistent push-to-talk mode.",
    )
    parser.add_argument(
        "--ptt-key",
        default="rctrl",
        choices=["rctrl", "ralt", "scroll_lock", "pause"],
        help="Push-to-talk key for daemon mode (default: rctrl).",
    )
    parser.add_argument(
        "--no-enter",
        action="store_true",
        help="Paste text but don't auto-press Enter (daemon mode).",
    )
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.list_devices:
        list_devices()
        sys.exit(0)

    try:
        api_key = get_api_key()
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.daemon:
        conflicts = []
        if args.transcribe_only:
            conflicts.append("-t/--transcribe-only")
        if args.clipboard:
            conflicts.append("-c/--clipboard")
        if args.file:
            conflicts.append("file argument")
        if conflicts:
            parser.error(f"--daemon conflicts with: {', '.join(conflicts)}")
        daemon_mode(api_key, args.lang, args.device, args.ptt_key, not args.no_enter)
        return

    tmp_file = None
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
            print("Transcription copied to clipboard.")
        elif not args.transcribe_only:
            send_to_claude(text, continue_session=args.continue_session, cwd=args.cwd)

    except TranscriptionError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        if tmp_file and os.path.exists(tmp_file):
            os.unlink(tmp_file)


if __name__ == "__main__":
    main()
