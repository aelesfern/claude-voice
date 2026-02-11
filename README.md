# claude-voice

Voice interface for [Claude Code](https://docs.anthropic.com/en/docs/claude-code). Record from your mic or pass audio files, transcribe via Groq's Whisper API, and pipe the result into Claude Code.

## Prerequisites

- Python 3.10+
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) installed and available in PATH
- A [Groq](https://groq.com) API key (free tier available)

## Getting your Groq API key

1. Go to [console.groq.com](https://console.groq.com) and create an account (Google/GitHub sign-in available)
2. Navigate to **API Keys** in the left sidebar
3. Click **Create API Key**, give it a name, and copy the key
4. Create a `.env` file in the project root:
   ```
   GROQ_API_KEY=gsk_your_key_here
   ```
   Or export it directly: `export GROQ_API_KEY=gsk_your_key_here`

## Installation

```bash
git clone <repo-url>
cd claude-voice
pip install -r requirements.txt
```

### System dependencies

**Windows**: No extra dependencies. Daemon mode uses `pynput` with native Win32 key suppression.

**macOS**: You may need to grant Terminal/iTerm accessibility permissions for `pynput` to capture global key events (System Preferences > Privacy & Security > Accessibility).

**Linux**: Clipboard requires `xclip`. Daemon mode needs X11 for `pynput`:
```bash
sudo apt install xclip
```

## Usage

### One-shot mode (default)

Record from mic, transcribe, and send to Claude Code:

```bash
python voice.py
```

Press **Enter** to stop recording. The transcription is sent to `claude -p` automatically.

#### Common options

```bash
# Transcribe an audio file instead of recording
python voice.py recording.mp3

# Transcribe only (print text, don't send to Claude)
python voice.py -t recording.wav

# Copy transcription to clipboard
python voice.py -c

# Continue the last Claude conversation
python voice.py --continue

# Set transcription language (default: es)
python voice.py --lang en

# List available audio input devices
python voice.py --list-devices

# Use a specific input device
python voice.py --device 3
```

Supported audio formats: mp3, wav, ogg, m4a, flac, webm, mp4.

### Daemon mode (push-to-talk)

Persistent background mode. Hold a key to record, release to transcribe and paste into the focused window.

```bash
python voice.py --daemon
```

This starts a loop that:
1. Waits for you to **hold** the PTT key (Right Ctrl by default)
2. Records audio while the key is held
3. Transcribes via Groq on release
4. Pastes the text into the focused application and presses Enter

#### Daemon options

```bash
# Use Right Alt as PTT key
python voice.py --daemon --ptt-key ralt

# Paste without auto-pressing Enter
python voice.py --daemon --no-enter

# Combine with device and language
python voice.py --daemon --device 3 --lang en
```

#### PTT key choices

| `--ptt-key`    | Key         | Notes                                   |
|----------------|-------------|-----------------------------------------|
| `rctrl`        | Right Ctrl  | Default. Suppressed on Windows.         |
| `ralt`         | Right Alt   | Good alternative if RCtrl conflicts.    |
| `scroll_lock`  | Scroll Lock | Inert in most terminals.                |
| `pause`        | Pause/Break | Inert in most terminals.                |

Stop the daemon with **Ctrl+C**.

## All CLI flags

| Flag                | Description                                    |
|---------------------|------------------------------------------------|
| `file`              | Audio file to transcribe (positional, optional) |
| `-t, --transcribe-only` | Print transcription only, don't send to Claude |
| `-c, --clipboard`   | Copy transcription to clipboard                |
| `--continue`        | Continue the last Claude conversation          |
| `--cwd DIR`         | Working directory for Claude Code              |
| `--lang CODE`       | Transcription language (default: `es`)         |
| `--list-devices`    | List audio input devices and exit              |
| `--device ID`       | Audio input device index                       |
| `--daemon`          | Run in push-to-talk daemon mode                |
| `--ptt-key KEY`     | PTT key: `rctrl`, `ralt`, `scroll_lock`, `pause` |
| `--no-enter`        | Daemon: paste without pressing Enter           |

## How it works

```
Mic / File  -->  Groq Whisper API  -->  Claude Code (claude -p)
                                    -->  Clipboard (-c)
                                    -->  stdout (-t)
```

In daemon mode, the transcription is pasted into the focused window via simulated Ctrl+V, making it work with any application (terminals, editors, chat apps, etc.).

## License

MIT
