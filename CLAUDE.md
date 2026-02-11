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
```

## Architecture

Single-file CLI (`voice.py`) with a linear pipeline:

1. **Audio input** — either mic recording via `sounddevice` (streams chunks until Enter) or a file path argument
2. **Transcription** — sends audio to Groq Whisper API (`whisper-large-v3-turbo`)
3. **Output routing** — one of:
   - Pipe text to `claude -p` (default)
   - Print transcription only (`-t`)
   - Copy to system clipboard (`-c`)

Key constants at module top: `GROQ_TRANSCRIPTION_URL`, `GROQ_MODEL`, `SUPPORTED_FORMATS`, `SAMPLE_RATE`.

Default transcription language is Spanish (`es`).
