# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

claude-voice is a CLI tool that provides a voice interface for Claude Code. It records audio from the microphone (or accepts audio files), transcribes via Groq's Whisper API, and pipes the transcription into `claude -p` for processing.

## Setup & Usage

See [README.md](README.md) for installation, Groq API key setup, and full CLI usage.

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
