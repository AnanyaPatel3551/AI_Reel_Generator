# AI Reel Generator (`/reel`)

An automated **9:16 (1080×1920) Instagram Reel** generation pipeline powered by **ElevenLabs** (voiceover + word timestamps), **FFmpeg** (audio mixing & `-14 LUFS` mastering), **GSAP / SVG / Three.js**, and **HyperFrames**.

## Generated Sample Videos
Watch the generated output Reels here:
**[Google Drive — Generated Videos](https://drive.google.com/drive/folders/1sQCc7G1lbZaC569bf_ENUH5c3DC6Rpmk?usp=drive_link)**

## Modes
- **`character`**: Dark chalkboard theme with animated SVG mascot (`nova_rig.svg` + `nova.js`) featuring automatic vowel-based lip-sync, blinking, gestures, and live SVG diagrams.
- **`motion`**: Light editorial kinetic-typography template (`Instrument Serif`, `Anton`, `Inter`) with blurred blobs, meters, charts, and code-built visuals.

## Project Structure
- `SKILL.md` — Claude Skill playbook (script → storyboard → audio → render → caption)
- `scripts/reelkit.py` — Setup, Pydantic validation, asset preview, composition builder, and packaging
- `scripts/mix.py` — FFmpeg audio mixer (voice + sidechain-ducked music + timed SFX)
- `scripts/elevenlabs_api.py` & `scripts/server.py` — Local ElevenLabs REST client and live browser testing studio
- `assets/` — HTML templates and shared SFX
- `clients/lumen-learn/` — Brand config (`brand.json`), Nova character rig, and background music

## Quick Start (Local Testing Studio)
1. Add your ElevenLabs API key (with `Text to Speech` permission) to `.env`:
   ```env
   ELEVENLABS_API_KEY=your_api_key_here
   ```
2. Initialize dependencies (one-time) and start the local studio:
   ```powershell
   python scripts/reelkit.py init .
   python scripts/server.py
   ```
3. Open `http://127.0.0.1:8765` in your browser to preview live animations or render `reel.mp4`.
