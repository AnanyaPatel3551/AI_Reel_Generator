#!/usr/bin/env python3
"""ElevenLabs REST API helper for local /reel execution (reads ELEVENLABS_API_KEY from .env)."""
import base64
import json
import os
import re
import urllib.error
import urllib.request


def load_dotenv(env_path=None):
    """Load key=value pairs from .env into os.environ if not already set."""
    if env_path is None:
        env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def get_api_key():
    load_dotenv()
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY not found in environment or .env file.")
    return key


def alignment_to_words(alignment):
    """Convert ElevenLabs character-level alignment dict into [[word, start, end], ...]."""
    if not alignment:
        return []
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []

    words = []
    cur_chars = []
    cur_start = None
    cur_end = None
    in_bracket = False

    for ch, s, e in zip(chars, starts, ends):
        if ch == "[":
            if cur_chars:
                tok = "".join(cur_chars).strip()
                if tok:
                    words.append([tok, round(cur_start, 3), round(cur_end, 3)])
                cur_chars = []
                cur_start = None
                cur_end = None
            in_bracket = True
            continue
        if in_bracket:
            if ch == "]":
                in_bracket = False
            continue
        if ch.isspace():
            if cur_chars:
                tok = "".join(cur_chars).strip()
                if tok:
                    words.append([tok, round(cur_start, 3), round(cur_end, 3)])
                cur_chars = []
                cur_start = None
                cur_end = None
        else:
            if cur_start is None:
                cur_start = s
            cur_end = e
            cur_chars.append(ch)

    if cur_chars:
        tok = "".join(cur_chars).strip()
        if tok:
            words.append([tok, round(cur_start, 3), round(cur_end, 3)])

    # Clean out any leftover tag-only tokens just in case
    return [w for w in words if w[0] and not re.fullmatch(r"\[.*\]", w[0])]


def generate_tts_with_timestamps(text, voice_id, model_id="eleven_v3", out_dir=None):
    """Call ElevenLabs TTS /with-timestamps and write voice.mp3 + words.json."""
    api_key = get_api_key()
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128"
    payload = json.dumps({
        "text": text,
        "model_id": model_id,
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ElevenLabs API error {exc.code}: {body}") from exc

    audio_b64 = data.get("audio_base64")
    if not audio_b64:
        raise RuntimeError("ElevenLabs response missing audio_base64")

    alignment = data.get("alignment") or data.get("normalized_alignment")
    words = alignment_to_words(alignment)
    if not words:
        raise RuntimeError("ElevenLabs response missing usable alignment data")

    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "voice.mp3"), "wb") as fh:
            fh.write(base64.b64decode(audio_b64))
        with open(os.path.join(out_dir, "words.json"), "w", encoding="utf-8") as fh:
            json.dump(words, fh, indent=2)

    return words


def list_voices():
    """Fetch available ElevenLabs voices for the configured API key."""
    api_key = get_api_key()
    req = urllib.request.Request(
        "https://api.elevenlabs.io/v1/voices",
        headers={"xi-api-key": api_key, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [
        {"voice_id": v.get("voice_id"), "name": v.get("name"), "category": v.get("category")}
        for v in data.get("voices", [])
    ]


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 4:
        print("Usage: elevenlabs_api.py <out_dir> <voice_id> <text> [model_id]")
        sys.exit(1)
    out_dir, voice_id, text = sys.argv[1], sys.argv[2], sys.argv[3]
    model_id = sys.argv[4] if len(sys.argv) > 4 else "eleven_v3"
    ws = generate_tts_with_timestamps(text, voice_id, model_id, out_dir)
    print(f"Generated voice.mp3 + words.json ({len(ws)} words, ends {ws[-1][2]}s)")
