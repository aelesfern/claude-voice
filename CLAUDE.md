# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

claude-voice is a CLI tool that provides a voice interface for Claude Code. It records audio from the microphone (or accepts audio files), transcribes via Groq's Whisper API, and pipes the transcription into `claude -p` for processing.

## Setup

```bash
pip install -r requirements.txt
```

Requires a `GROQ_API_KEY` in `.env` or exported as an environment variable.

## Usage

```bash
# Record from mic, transcribe, send to Claude Code
python voice.py

# Transcribe an audio file and send to Claude Code
python voice.py recording.mp3

# Transcribe only (no Claude)
python voice.py -t recording.wav

# Copy transcription to clipboard
python voice.py -c

# Continue last Claude conversation
python voice.py --continue

# Set transcription language (default: es)
python voice.py --lang en

# List available audio input devices
python voice.py --list-devices

# Record using a specific input device
python voice.py --device 3

# Daemon mode: persistent push-to-talk (hold key to record, release to transcribe+paste)
python voice.py --daemon

# Daemon with Right Alt as PTT key
python voice.py --daemon --ptt-key ralt

# Daemon without auto-Enter (paste only)
python voice.py --daemon --no-enter

# Daemon with specific device and language
python voice.py --daemon --device 3 --lang en
```

## Architecture

Single-file CLI (`voice.py`) with two modes:

### One-shot mode (default)
Linear pipeline: audio input → transcription → output routing.

1. **Audio input** — either mic recording via `sounddevice` (streams chunks until Enter) or a file path argument
2. **Transcription** — sends audio to Groq Whisper API (`whisper-large-v3-turbo`)
3. **Output routing** — one of:
   - Pipe text to `claude -p` (default)
   - Print transcription only (`-t`)
   - Copy to system clipboard (`-c`)

### Daemon mode (`--daemon`)
Persistent push-to-talk loop. State machine: `IDLE → RECORDING → TRANSCRIBING → PASTING → IDLE`.

- **pynput Listener thread** detects PTT key press/release, starts/stops audio stream
- **Worker thread** (per utterance): audio → WAV → Groq API → clipboard → simulate Ctrl+V + Enter
- PTT key is suppressed on Windows via `win32_event_filter` to prevent it reaching the focused app
- PTT key options via `--ptt-key`:
  | Value          | Key          | VK code | Notes                              |
  |----------------|--------------|---------|------------------------------------|
  | `rctrl`        | Right Ctrl   | `0xA3`  | Default. Suppressed on Windows.    |
  | `ralt`         | Right Alt    | `0xA5`  | Good alternative if RCtrl conflicts.|
  | `scroll_lock`  | Scroll Lock  | `0x91`  | Inert in most terminals.           |
  | `pause`        | Pause/Break  | `0x13`  | Inert in most terminals.           |

Key constants at module top: `GROQ_TRANSCRIPTION_URL`, `GROQ_MODEL`, `SUPPORTED_FORMATS`, `SAMPLE_RATE`.

Default transcription language is Spanish (`es`).
