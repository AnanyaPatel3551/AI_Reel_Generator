#!/usr/bin/env python3
"""Mix voice + ducked music bed + timed SFX into one track at about -14 LUFS.

usage: mix.py <reel_dir> <music.mp3> <sfx_dir> <duration_s>
reads  <reel_dir>/voice.mp3 and <reel_dir>/sfx.json  ([["whoosh", 4.6, -6], ...] = name, time s, gain dB)
writes <reel_dir>/mix.wav
"""
import json, subprocess, sys, os

reel, music, sfx_dir, dur = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
with open(os.path.join(reel, "sfx.json"), encoding="utf-8") as fh:
    cues = json.load(fh)

inputs = ["-i", os.path.join(reel, "voice.mp3"), "-stream_loop", "-1", "-i", music]
for name, _, _ in cues:
    inputs += ["-i", os.path.join(sfx_dir, f"{name}.mp3")]

f = []
# voice: light clean-up, keep it on top
f.append(f"[0:a]aresample=48000,highpass=f=80,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,apad=whole_dur={dur},asplit=2[v][vkey]")
# music bed: fade in/out, sit low, duck further under the voice
f.append(f"[1:a]aresample=48000,atrim=0:{dur},volume=-17dB,afade=t=in:d=0.6,afade=t=out:st={dur-1.5}:d=1.5[mraw]")
f.append("[mraw][vkey]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[m]")
labels = ["[v]", "[m]"]
for i, (name, t, gain) in enumerate(cues):
    ms = max(0, int(t * 1000))
    f.append(f"[{i+2}:a]aresample=48000,volume={gain}dB,adelay={ms}|{ms}[s{i}]")
    labels.append(f"[s{i}]")
f.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:dropout_transition=0,atrim=0:{dur}[pre]")
f.append("[pre]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[out]")

cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(f),
       "-map", "[out]", "-ac", "2", "-ar", "48000", os.path.join(reel, "mix.wav")]
subprocess.run(cmd, check=True)
print("mix ok")
