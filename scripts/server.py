#!/usr/bin/env python3
"""Local live testing studio & runner for the /reel pipeline."""
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
NODE_DIR = os.path.join(WORK, "node")
KIT_DIR = os.path.join(WORK, "kit")
REELS_DIR = os.path.join(WORK, "reels")

os.environ.setdefault("REELKIT_NODE", NODE_DIR)
os.environ.setdefault("REELKIT_KIT", KIT_DIR)
os.environ.setdefault("REELKIT_REELS", REELS_DIR)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from elevenlabs_api import generate_tts_with_timestamps, list_voices, load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

DEMO_SCRIPT = (
    "[curious] Your brain is deleting what you studied... on purpose. "
    "Not because you're bad at studying. "
    "[intrigued] In 1885, Hermann Ebbinghaus tested himself on nonsense syllables like DAX, BOK, and YAT. "
    "He discovered the forgetting curve: within twenty-four hours, most of what you read is gone. "
    "[surprised] But here's the twist. Every time you pull an answer OUT of your head, "
    "[excited] the curve flattens, and each spaced review resets your memory. "
    "Same study hours. Way more sticks. "
    "[warmly] Save this for exam week, and send it to the friend who crams."
)

DEMO_SFX = [
    ["whoosh", 4.2, -9],
    ["pop", 7.5, -8],
    ["chalk", 14.5, -10],
    ["riser", 19.5, -10],
    ["glitch", 21.0, -8],
    ["ding", 26.5, -8],
    ["whoosh", 31.0, -9],
    ["pop", 34.5, -8],
]


def _env():
    env = os.environ.copy()
    env["REELKIT_NODE"] = NODE_DIR
    env["REELKIT_KIT"] = KIT_DIR
    env["REELKIT_REELS"] = REELS_DIR
    return env


def _load_brand(client="lumen-learn"):
    p = os.path.join(KIT_DIR if os.path.exists(KIT_DIR) else ROOT, "clients", client, "brand.json")
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _find_word_time(words, pattern, default_t, after=0.0):
    rx = re.compile(pattern, re.IGNORECASE)
    for w, s, _ in words:
        if s >= after and rx.search(w):
            return s
    return default_t


def _rescale_character_template(template_html, words, duration):
    """Align the built-in Ebbinghaus character.html keyframes to actual spoken word timestamps."""
    t_purpose = _find_word_time(words, r"purpose", 3.6)
    t_not = _find_word_time(words, r"^not$", 4.5, t_purpose)
    t_bad = _find_word_time(words, r"bad|studying", 6.2, t_not)
    t_1885 = _find_word_time(words, r"1885|ebbinghaus", 7.8, t_bad)
    t_syl = _find_word_time(words, r"syllables|dax|bok", 11.5, t_1885)
    t_curve = _find_word_time(words, r"forgetting|curve", 14.8, t_syl)
    t_gone = _find_word_time(words, r"gone", 17.5, t_curve)
    t_twist = _find_word_time(words, r"twist", 19.8, t_gone)
    t_out = _find_word_time(words, r"^out$", 22.8, t_twist)
    t_flat = _find_word_time(words, r"flattens|spaced|review", 24.5, t_out)
    t_same = _find_word_time(words, r"^same$", 29.0, t_flat)
    t_save = _find_word_time(words, r"^save$", 32.0, t_same)

    # Map original 40.4s landmark times cleanly using piecewise scaling to duration
    scale = duration / 40.4
    def sc(orig):
        return round(orig * scale, 2)

    # Replace specific anchor numbers only in the JS section after /* ---------- scenes ---------- */
    head, marker, body = template_html.partition("/* ---------- scenes ---------- */")
    if not marker:
        return template_html

    # Scale numeric timestamps in scene calls safely via proportional remap
    landmarks = [
        (0.0, 0.0),
        (4.55, max(t_not - 0.1, sc(4.55))),
        (7.8, max(t_1885 - 0.25, sc(7.8))),
        (15.5, max(t_curve - 0.3, sc(15.5))),
        (21.5, max(t_twist - 0.4, sc(21.5))),
        (27.25, max(t_flat - 0.2, sc(27.25))),
        (32.3, max(t_same - 0.15, sc(32.3))),
        (35.55, max(t_save - 0.2, sc(35.55))),
        (40.4, duration),
    ]

    def map_t(val):
        if val <= 0:
            return 0.0
        for i in range(len(landmarks) - 1):
            x0, y0 = landmarks[i]
            x1, y1 = landmarks[i + 1]
            if val <= x1 and x1 > x0:
                frac = (val - x0) / (x1 - x0)
                return round(y0 + frac * (y1 - y0), 2)
        return round(duration - 0.2, 2)

    # Remap floating-point timestamps in scene/nova calls (values between 0.1 and 40.5)
    cap_marker = "/* ---------- captions"
    anim_part, cap_sig, cap_part = body.partition(cap_marker)

    def repl_num(m):
        txt = m.group(0)
        # Skip hex, css, negative, or integers in random(-6,6)
        v = float(txt)
        if "." not in txt and v not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10):
            return txt
        if 0.05 <= v <= 40.5:
            # Avoid scaling durations/easings inside { ... } by only targeting comma-preceded or bracketed times
            return str(map_t(v))
        return txt

    # Targeted replacement for (..., t) and [t, "gesture"]
    anim_part = re.sub(r'(?<=[\[,])\s*(\d+\.\d+)(?=\s*[,)\]])', lambda m: f" {map_t(float(m.group(1)))}" if m.group(0).startswith(" ") else str(map_t(float(m.group(1)))), anim_part)
    # Also fix second numeric arg in scene("#sN", a, b)
    anim_part = re.sub(r'scene\("(#s\d+)",\s*([\d.]+),\s*([\d.]+)\)', lambda m: f'scene("{m.group(1)}", {map_t(float(m.group(2)))}, {map_t(float(m.group(3)))})', anim_part)
    # Restore duration:.xx inside object literals (matched `, duration:.xx` shouldn't have matched `duration:` since preceded by `:`, which is safe!)
    return head + marker + anim_part + cap_sig + cap_part


def _build_custom_html(mode, brand, words, duration):
    """Build a dynamic multi-scene HTML composition from arbitrary spoken words."""
    # Group words into 5-7 visual scenes of ~6-15 words each
    n = len(words)
    target_scenes = max(3, min(6, max(1, n // 8)))
    chunk_size = max(1, (n + target_scenes - 1) // target_scenes)
    scene_groups = [words[i:i + chunk_size] for i in range(0, n, chunk_size)]

    scenes_html = []
    scenes_js = []
    gestures = []
    gesture_cycle = ["point", "surprised", "think", "pointHigh", "tap", "excited", "happy"]

    for idx, grp in enumerate(scene_groups):
        sid = f"sc{idx + 1}"
        t0 = 0.0 if idx == 0 else max(0.0, grp[0][1] - 0.12)
        t1 = duration if idx == len(scene_groups) - 1 else max(t0 + 0.4, scene_groups[idx + 1][0][1] - 0.12)

        # Split group text into 2-3 dramatic typographic lines
        raw_words = [w[0] for w in grp]
        mid = max(1, len(raw_words) // 2)
        line1 = html.escape(" ".join(raw_words[:min(3, len(raw_words))]))
        line2 = html.escape(" ".join(raw_words[min(3, len(raw_words)):min(7, len(raw_words))]))
        line3 = html.escape(" ".join(raw_words[min(7, len(raw_words)):]))

        if mode == "character":
            scenes_html.append(
                f'<div id="{sid}" class="scene clip" data-start="0" data-duration="__D__" data-track-index="{idx + 1}">'
                f'<div class="h sm" id="{sid}a" style="top:90px;white-space:normal;padding:0 70px">{line1}</div>'
                f'<div class="h mid y" id="{sid}b" style="top:260px;white-space:normal;padding:0 60px">{line2 or line1}</div>'
                f'<div class="h hand bl" id="{sid}c" style="top:520px;font-size:68px;white-space:normal;padding:0 80px">{line3}</div>'
                f'</div>'
            )
            scenes_js.append(f'scene("#{sid}", {t0:.2f}, {t1:.2f});')
            scenes_js.append(f'pop("#{sid}a", {t0 + 0.08:.2f}, {{opacity:0,y:30,scale:.9}});')
            if line2:
                t_mid = grp[min(3, len(grp) - 1)][1]
                scenes_js.append(f'pop("#{sid}b", {t_mid:.2f}, {{opacity:0,scale:1.25}});')
            if line3:
                t_end = grp[min(7, len(grp) - 1)][1]
                scenes_js.append(f'fadeIn("#{sid}c", {t_end:.2f}, .28);')
            gestures.append([round(t0 + 0.1, 2), gesture_cycle[idx % len(gesture_cycle)]])
        else:
            scenes_html.append(
                f'<div id="{sid}" class="scene clip" data-start="0" data-duration="__D__" data-track-index="{idx + 1}">'
                f'<div class="c serif" id="{sid}a" style="top:160px;font-size:92px;white-space:normal;padding:0 70px">{line1}</div>'
                f'<div class="c heavy blue" id="{sid}b" style="top:380px;font-size:136px;white-space:normal;padding:0 60px">{line2 or line1}</div>'
                f'<div class="c geo" id="{sid}c" style="top:760px;font-size:56px;white-space:normal;padding:0 90px">{line3}</div>'
                f'</div>'
            )
            scenes_js.append(f'scene("#{sid}", {t0:.2f}, {t1:.2f});')
            scenes_js.append(f'blurIn("#{sid}a", {t0 + 0.05:.2f});')
            if line2:
                t_mid = grp[min(3, len(grp) - 1)][1]
                scenes_js.append(f'slam("#{sid}b", {t_mid:.2f});')
            if line3:
                t_end = grp[min(7, len(grp) - 1)][1]
                scenes_js.append(f'popIn("#{sid}c", {t_end:.2f}, {{y:40,scale:.9}});')

    brand_name = html.escape(brand.get("name", "LUMEN LEARN").upper())

    if mode == "character":
        tmpl = open(os.path.join(KIT_DIR, "assets", "templates", "character.html"), encoding="utf-8").read()
        head = tmpl.split("<!-- S1 hook -->")[0].replace("LUMEN LEARN", brand_name)
        tail_cap = tmpl[tmpl.index("/* ---------- captions"):]
        return (
            head
            + "\n  ".join(scenes_html)
            + '\n  <div id="nova" class="clip" data-start="0" data-duration="__D__" data-track-index="8"><!--NOVA_RIG--></div>'
            + '\n  <div id="cap" class="clip" data-start="0" data-duration="__D__" data-track-index="10"></div>\n</div>\n<script>\n'
            + 'const D = __D__, W = __WORDS__;\nconst tl = gsap.timeline({ paused: true });\n'
            + 'const pop = (sel, t, from={scale:.4,opacity:0}) => tl.fromTo(sel, from, {scale:1,opacity:1,y:0,rotation:from.rotation?0:undefined,duration:.32,ease:"back.out(2.2)"}, t);\n'
            + 'const fadeIn = (sel,t,dur=.2)=>tl.fromTo(sel,{opacity:0},{opacity:1,duration:dur},t);\n'
            + 'const scene = (id,a,b)=>{tl.set(id,{opacity:1},a);tl.set(id,{opacity:0},b);};\n'
            + "\n".join(scenes_js)
            + f"\nnovaAnimate(tl, W, D, {{ gestures: {json.dumps(gestures)} }});\n"
            + tail_cap
        )
    else:
        tmpl = open(os.path.join(KIT_DIR, "assets", "templates", "motion.html"), encoding="utf-8").read()
        head = tmpl.split("<!-- S1 hook -->")[0].replace("LUMEN LEARN", brand_name)
        tail_cap = tmpl[tmpl.index("/* captions:"):]
        return (
            head
            + "\n  ".join(scenes_html)
            + '\n  <div id="cap" class="clip" data-start="0" data-duration="__D__" data-track-index="9"></div>\n</div>\n<script>\n'
            + 'const D=__D__, W=__WORDS__;\nconst tl=gsap.timeline({paused:true});\n'
            + 'const scene=(id,a,b)=>{tl.set(id,{opacity:1},a);tl.set(id,{opacity:0},b);};\n'
            + 'const blurIn=(sel,t,d=.4)=>tl.fromTo(sel,{opacity:0,filter:"blur(20px)",x:-40},{opacity:1,filter:"blur(0px)",x:0,duration:d,ease:"power3.out"},t);\n'
            + 'const popIn=(sel,t,from={scale:.3})=>tl.fromTo(sel,{opacity:0,...from},{opacity:1,scale:1,y:0,x:0,rotation:0,duration:.4,ease:"back.out(1.8)"},t);\n'
            + 'const slam=(sel,t)=>tl.fromTo(sel,{opacity:0,scale:1.9,filter:"blur(10px)"},{opacity:1,scale:1,filter:"blur(0px)",duration:.26,ease:"power4.out"},t);\n'
            + 'tl.to("#bl1",{x:160,y:120,duration:D,ease:"sine.inOut"},0);\n'
            + 'tl.to("#bl2",{x:-180,y:-200,duration:D,ease:"sine.inOut"},0);\n'
            + 'tl.to("#bl3",{x:120,y:-260,duration:D,ease:"sine.inOut"},0);\n'
            + "\n".join(scenes_js)
            + "\n"
            + tail_cap
        )


def run_generation(job_id, text, client="lumen-learn", mode="character", voice_id=None, is_demo=False, render_mp4=False):
    """Generate TTS, word timings, audio mix, HTML composition, and optionally render MP4."""
    t_start = time.time()
    job_dir = os.path.join(REELS_DIR, job_id)
    comp_dir = os.path.join(job_dir, "comp")
    shutil.rmtree(comp_dir, ignore_errors=True)
    os.makedirs(job_dir, exist_ok=True)

    brand = _load_brand(client)
    el = brand.get("elevenlabs", {})
    vid = voice_id or el.get("voice_id")
    model_id = el.get("tts_model", "eleven_v3")

    # 1. ElevenLabs TTS + timestamps
    words = generate_tts_with_timestamps(text, vid, model_id, out_dir=job_dir)
    duration = round(words[-1][2] + 1.3, 2)

    # 2. SFX cues + FFmpeg audio mix
    if is_demo:
        sfx_cues = [c for c in DEMO_SFX if c[1] < duration - 0.5]
    else:
        sfx_cues = [["whoosh", 0.1, -10]]
        if duration > 4:
            sfx_cues.append(["pop", round(duration * 0.35, 2), -9])
        if duration > 7:
            sfx_cues.append(["ding", round(duration * 0.7, 2), -9])

    with open(os.path.join(job_dir, "sfx.json"), "w", encoding="utf-8") as fh:
        json.dump(sfx_cues, fh, indent=2)

    music_path = os.path.join(KIT_DIR, "clients", client, "music", f"{mode}.mp3")
    sfx_dir = os.path.join(KIT_DIR, "assets", "sfx")
    subprocess.run(
        [sys.executable, os.path.join(KIT_DIR, "scripts", "mix.py"), job_dir, music_path, sfx_dir, str(duration)],
        check=True, env=_env(),
    )

    # 3. Build composition
    reelkit_py = os.path.join(KIT_DIR, "scripts", "reelkit.py")
    subprocess.run(
        [sys.executable, reelkit_py, "build", job_dir, client, mode, str(duration)],
        check=True, env=_env(),
    )

    src_html_path = os.path.join(comp_dir, "index.src.html")
    if is_demo and mode == "character":
        raw_tmpl = open(os.path.join(KIT_DIR, "assets", "templates", "character.html"), encoding="utf-8").read()
        edited_html = _rescale_character_template(raw_tmpl, words, duration)
    else:
        edited_html = _build_custom_html(mode, brand, words, duration)

    with open(src_html_path, "w", encoding="utf-8") as fh:
        fh.write(edited_html)

    subprocess.run(
        [sys.executable, reelkit_py, "build", job_dir, client, mode, str(duration)],
        check=True, env=_env(),
    )

    mp4_path = os.path.join(job_dir, "reel.mp4")
    if render_mp4:
        render_job_mp4(job_id)

    elapsed = round(time.time() - t_start, 2)
    meta = {
        "job_id": job_id,
        "client": client,
        "mode": mode,
        "voice_id": vid,
        "duration": duration,
        "word_count": len(words),
        "elapsed_seconds": elapsed,
        "has_mp4": os.path.exists(mp4_path),
    }
    with open(os.path.join(job_dir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return meta


def render_job_mp4(job_id):
    job_dir = os.path.join(REELS_DIR, job_id)
    comp_dir = os.path.join(job_dir, "comp")
    out_mp4 = os.path.join(job_dir, "reel.mp4")
    hf_bin = os.path.join(NODE_DIR, "node_modules", ".bin", "hyperframes.cmd" if os.name == "nt" else "hyperframes")
    subprocess.run(
        [hf_bin, "render", "-o", out_mp4, "--frames-cache-dir", "off", "--low-memory-mode", "--quiet"],
        cwd=comp_dir, check=True, env=_env(),
    )
    meta_p = os.path.join(job_dir, "meta.json")
    if os.path.exists(meta_p):
        meta = json.load(open(meta_p, encoding="utf-8"))
        meta["has_mp4"] = os.path.exists(out_mp4)
        json.dump(meta, open(meta_p, "w", encoding="utf-8"), indent=2)
    return out_mp4


UI_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>/reel — Live Testing Studio</title>
<style>
  :root { --bg:#0b0f1a; --card:#131a2b; --border:#25314d; --text:#f3f2ee; --muted:#9aa4b8; --accent:#FFD23F; --blue:#3A86FF; }
  * { box-sizing:border-box; margin:0; padding:0; }
  body { background:var(--bg); color:var(--text); font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif; min-height:100vh; }
  header { padding:16px 24px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; }
  header h1 { font-size:18px; letter-spacing:.03em; display:flex; align-items:center; gap:10px; }
  header h1 span { color:var(--accent); }
  .pill { font-size:12px; padding:4px 10px; border-radius:999px; background:#1c2742; color:#9cc3ff; border:1px solid var(--border); }
  main { display:grid; grid-template-columns: 440px 1fr; gap:24px; padding:24px; max-width:1360px; margin:0 auto; }
  @media (max-width:960px) { main { grid-template-columns: 1fr; } }
  .card { background:var(--card); border:1px solid var(--border); border-radius:16px; padding:20px; display:flex; flex-direction:column; gap:14px; }
  label { display:block; font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); margin-bottom:6px; }
  select, textarea, input { width:100%; background:#0c1220; color:var(--text); border:1px solid var(--border); border-radius:10px; padding:10px 12px; font:inherit; }
  textarea { min-height:170px; resize:vertical; line-height:1.45; }
  .row2 { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  .btns { display:flex; flex-wrap:wrap; gap:10px; }
  button { cursor:pointer; border:0; border-radius:10px; padding:10px 16px; font:600 13px/1 system-ui,sans-serif; transition:.15s; }
  .primary { background:var(--accent); color:#0b0f1a; }
  .primary:hover { filter:brightness(1.06); }
  .secondary { background:#233152; color:var(--text); }
  .secondary:hover { background:#2d3f68; }
  button:disabled { opacity:.5; cursor:wait; }
  .status { font-size:13px; padding:10px 12px; border-radius:10px; background:#0c1220; border:1px solid var(--border); color:#9cc3ff; min-height:42px; white-space:pre-wrap; }
  .stageWrap { display:flex; flex-direction:column; align-items:center; gap:14px; }
  .tabs { display:flex; gap:8px; width:100%; }
  .tab { background:#0c1220; color:var(--muted); border:1px solid var(--border); }
  .tab.active { background:var(--blue); color:#fff; border-color:var(--blue); }
  .phone { width:360px; height:640px; border-radius:28px; overflow:hidden; border:6px solid #222c44; background:#000; position:relative; box-shadow:0 24px 60px rgba(0,0,0,.5); }
  .phone iframe { width:1080px; height:1920px; border:0; transform:scale(0.333333); transform-origin:0 0; pointer-events:none; }
  .phone video { width:100%; height:100%; object-fit:cover; }
  .controls { width:360px; display:flex; align-items:center; gap:10px; }
  .controls input[type=range] { flex:1; padding:0; }
  pre { background:#0c1220; border:1px solid var(--border); border-radius:10px; padding:12px; max-height:480px; overflow:auto; font-size:12px; width:100%; }
  a.dl { color:var(--accent); font-size:13px; text-decoration:none; font-weight:600; }
</style>
</head>
<body>
<header>
  <h1><span>/reel</span> Live Testing Studio</h1>
  <div class="pill">ElevenLabs API (.env) + HyperFrames + FFmpeg</div>
</header>
<main>
  <section class="card">
    <div class="row2">
      <div>
        <label>Mode</label>
        <select id="mode">
          <option value="character">character (Chalkboard + Nova)</option>
          <option value="motion">motion (Light Editorial)</option>
        </select>
      </div>
      <div>
        <label>Saved / Active Job</label>
        <select id="jobSelect"></select>
      </div>
    </div>
    <div>
      <label>ElevenLabs Voice</label>
      <select id="voiceSelect"><option value="">Loading voices...</option></select>
    </div>
    <div>
      <label>Voiceover Script (supports ElevenLabs v3 tags like [curious], [excited], [warmly])</label>
      <textarea id="scriptText"></textarea>
    </div>
    <div class="btns">
      <button class="primary" id="btnGen">Generate Audio &amp; Build Live Preview</button>
      <button class="secondary" id="btnRender">Render MP4</button>
      <button class="secondary" id="btnResetDemo">Load Ebbinghaus Preset</button>
    </div>
    <div class="status" id="status">Ready.</div>
  </section>

  <section class="card stageWrap">
    <div class="tabs">
      <button class="tab active" data-tab="live">Live HTML5 + GSAP Player</button>
      <button class="tab" data-tab="mp4">Rendered MP4</button>
      <button class="tab" data-tab="inspect">Words &amp; Meta</button>
    </div>

    <div id="pane-live" class="stageWrap">
      <div class="phone"><iframe id="compFrame"></iframe></div>
      <div class="controls">
        <button class="secondary" id="btnPlay">Play</button>
        <input type="range" id="scrubber" min="0" max="40" step="0.02" value="0" />
        <span id="timeLabel" style="font-variant-numeric:tabular-nums;font-size:12px;width:72px;text-align:right">0.0 / 0.0s</span>
      </div>
      <audio id="mixAudio" style="display:none"></audio>
    </div>

    <div id="pane-mp4" class="stageWrap" style="display:none">
      <div class="phone"><video id="mp4Player" controls playsinline></video></div>
      <a id="mp4Download" class="dl" href="#" download="reel.mp4">Download reel.mp4</a>
    </div>

    <div id="pane-inspect" style="display:none;width:100%">
      <pre id="inspectPre">Select a job to inspect words.json &amp; metadata.</pre>
    </div>
  </section>
</main>

<script>
const DEFAULT_SCRIPT = __DEMO_SCRIPT__;
const $ = id => document.getElementById(id);
let currentJob = null, duration = 0, rafId = null;

$("scriptText").value = DEFAULT_SCRIPT;
$("btnResetDemo").onclick = () => { $("scriptText").value = DEFAULT_SCRIPT; $("mode").value = "character"; };

document.querySelectorAll(".tab").forEach(b => b.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.remove("active"));
  b.classList.add("active");
  ["live","mp4","inspect"].forEach(t => $("pane-" + t).style.display = (b.dataset.tab === t ? "" : "none"));
});

async function refreshJobs(selectId) {
  const res = await fetch("/api/jobs");
  const data = await res.json();
  const sel = $("jobSelect");
  sel.innerHTML = "";
  data.jobs.forEach(j => {
    const o = document.createElement("option");
    o.value = j.job_id;
    o.textContent = `${j.job_id} (${j.mode}, ${j.duration}s${j.has_mp4 ? ", MP4" : ""})`;
    sel.appendChild(o);
  });
  if (selectId) sel.value = selectId;
  if (sel.value) loadJob(sel.value);
}

async function loadVoices() {
  try {
    const res = await fetch("/api/voices");
    const data = await res.json();
    const sel = $("voiceSelect");
    sel.innerHTML = "";
    (data.voices || []).forEach(v => {
      const o = document.createElement("option");
      o.value = v.voice_id;
      o.textContent = `${v.name} (${v.category || "voice"})`;
      if (v.voice_id === data.default_voice_id) o.selected = true;
      sel.appendChild(o);
    });
  } catch (e) {
    $("voiceSelect").innerHTML = `<option value="">Default from brand.json</option>`;
  }
}

function syncTimeline(t) {
  const win = $("compFrame").contentWindow;
  if (win && win.__timelines && win.__timelines.main) {
    win.__timelines.main.seek(t);
  }
  $("scrubber").value = t;
  $("timeLabel").textContent = `${t.toFixed(1)} / ${duration.toFixed(1)}s`;
}

function tick() {
  const a = $("mixAudio");
  if (!a.paused) {
    syncTimeline(a.currentTime);
    rafId = requestAnimationFrame(tick);
  }
}

$("btnPlay").onclick = () => {
  const a = $("mixAudio");
  if (a.paused) { a.play(); $("btnPlay").textContent = "Pause"; tick(); }
  else { a.pause(); $("btnPlay").textContent = "Play"; cancelAnimationFrame(rafId); }
};
$("mixAudio").onended = () => { $("btnPlay").textContent = "Play"; cancelAnimationFrame(rafId); syncTimeline(0); };
$("scrubber").oninput = () => {
  const t = parseFloat($("scrubber").value);
  $("mixAudio").currentTime = t;
  syncTimeline(t);
};

async function loadJob(jobId) {
  currentJob = jobId;
  const res = await fetch(`/api/job/${encodeURIComponent(jobId)}`);
  const info = await res.json();
  duration = info.meta.duration || 40;
  $("scrubber").max = duration;
  $("compFrame").src = `/reels/${jobId}/comp/index.html?t=${Date.now()}`;
  $("mixAudio").src = `/reels/${jobId}/mix.wav?t=${Date.now()}`;
  $("btnPlay").textContent = "Play";
  $("timeLabel").textContent = `0.0 / ${duration.toFixed(1)}s`;

  if (info.meta.has_mp4) {
    $("mp4Player").src = `/reels/${jobId}/reel.mp4?t=${Date.now()}`;
    $("mp4Download").href = `/reels/${jobId}/reel.mp4`;
    $("mp4Download").style.display = "";
  } else {
    $("mp4Player").removeAttribute("src");
    $("mp4Download").style.display = "none";
  }
  $("inspectPre").textContent = JSON.stringify({ meta: info.meta, words: info.words, sfx: info.sfx }, null, 2);
}

$("jobSelect").onchange = () => loadJob($("jobSelect").value);

$("btnGen").onclick = async () => {
  $("btnGen").disabled = true;
  $("status").textContent = "Calling ElevenLabs TTS API + mixing audio + building HTML5 composition...";
  try {
    const isDemo = $("scriptText").value.trim() === DEFAULT_SCRIPT.trim() && $("mode").value === "character";
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: $("scriptText").value,
        mode: $("mode").value,
        voice_id: $("voiceSelect").value || null,
        is_demo: isDemo,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Generation failed");
    $("status").textContent = `Built ${data.meta.job_id} (${data.meta.word_count} words, ${data.meta.duration}s) in ${data.meta.elapsed_seconds}s. Press Play on the live player!`;
    await refreshJobs(data.meta.job_id);
  } catch (e) {
    $("status").textContent = "Error: " + e.message;
  } finally {
    $("btnGen").disabled = false;
  }
};

$("btnRender").onclick = async () => {
  if (!currentJob) return;
  $("btnRender").disabled = true;
  $("status").textContent = `Rendering ${currentJob}/reel.mp4 via HyperFrames (takes ~20-40s)...`;
  try {
    const res = await fetch(`/api/render/${encodeURIComponent(currentJob)}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Render failed");
    $("status").textContent = `Rendered ${currentJob}/reel.mp4! Switch to the "Rendered MP4" tab to watch/download.`;
    await loadJob(currentJob);
  } catch (e) {
    $("status").textContent = "Error: " + e.message;
  } finally {
    $("btnRender").disabled = false;
  }
};

loadVoices();
refreshJobs();
</script>
</body>
</html>
""".replace("__DEMO_SCRIPT__", json.dumps(DEMO_SCRIPT))


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path):
        if not os.path.isfile(path):
            self.send_error(404)
            return
        ctype, _ = mimetypes.guess_type(path)
        if path.endswith(".js"):
            ctype = "application/javascript"
        elif path.endswith(".woff2"):
            ctype = "font/woff2"
        size = os.path.getsize(path)
        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            start_s, _, end_s = range_hdr[6:].partition("-")
            start = int(start_s) if start_s else 0
            end = int(end_s) if end_s else size - 1
            length = end - start + 1
            self.send_response(206)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            with open(path, "rb") as fh:
                fh.seek(start)
                self.wfile.write(fh.read(length))
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        with open(path, "rb") as fh:
            shutil.copyfileobj(fh, self.wfile)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        p = parsed.path
        if p == "/":
            b = UI_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif p == "/api/voices":
            brand = _load_brand()
            el = brand.get("elevenlabs", {})
            default_id = el.get("voice_id")
            try:
                voices = list_voices()
                self._send_json(200, {"voices": voices, "default_voice_id": default_id})
            except Exception as exc:
                self._send_json(200, {
                    "voices": [{"voice_id": default_id, "name": el.get("voice_name", "Brand Default"), "category": "brand default"}],
                    "default_voice_id": default_id,
                    "warning": str(exc),
                })
        elif p == "/api/jobs":
            os.makedirs(REELS_DIR, exist_ok=True)
            jobs = []
            for name in sorted(os.listdir(REELS_DIR), reverse=True):
                mp = os.path.join(REELS_DIR, name, "meta.json")
                if os.path.isfile(mp):
                    jobs.append(json.load(open(mp, encoding="utf-8")))
            self._send_json(200, {"jobs": jobs})
        elif p.startswith("/api/job/"):
            job_id = os.path.basename(p)
            jd = os.path.join(REELS_DIR, job_id)
            if not os.path.isdir(jd):
                self._send_json(404, {"error": "Not found"})
                return
            meta = json.load(open(os.path.join(jd, "meta.json"), encoding="utf-8"))
            meta["has_mp4"] = os.path.isfile(os.path.join(jd, "reel.mp4"))
            words = json.load(open(os.path.join(jd, "words.json"), encoding="utf-8")) if os.path.isfile(os.path.join(jd, "words.json")) else []
            sfx = json.load(open(os.path.join(jd, "sfx.json"), encoding="utf-8")) if os.path.isfile(os.path.join(jd, "sfx.json")) else []
            self._send_json(200, {"meta": meta, "words": words, "sfx": sfx})
        elif p.startswith("/reels/"):
            rel = urllib.parse.unquote(p[len("/reels/"):]).lstrip("/")
            full = os.path.abspath(os.path.join(REELS_DIR, rel))
            if not full.startswith(os.path.abspath(REELS_DIR)):
                self.send_error(403)
                return
            self._send_file(full)
        else:
            self.send_error(404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        p = parsed.path
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        if p == "/api/generate":
            try:
                job_id = f"test-{int(time.time())}"
                meta = run_generation(
                    job_id=job_id,
                    text=body.get("text", "").strip() or DEMO_SCRIPT,
                    mode=body.get("mode", "character"),
                    voice_id=body.get("voice_id"),
                    is_demo=bool(body.get("is_demo")),
                    render_mp4=False,
                )
                self._send_json(200, {"meta": meta})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
        elif p.startswith("/api/render/"):
            try:
                job_id = os.path.basename(p)
                render_job_mp4(job_id)
                self._send_json(200, {"ok": True})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        pass


def seed_offline_demo(render_mp4=True):
    """Create a complete playable sample Reel (00-offline-demo) with music + SFX + Nova without calling TTS."""
    job_id = "00-offline-demo"
    job_dir = os.path.join(REELS_DIR, job_id)
    comp_dir = os.path.join(job_dir, "comp")
    shutil.rmtree(comp_dir, ignore_errors=True)
    os.makedirs(job_dir, exist_ok=True)

    # Timed words aligned to assets/templates/character.html (40.4s)
    phrases = [
        (0.35, 4.35, "Your brain is deleting what you studied on purpose."),
        (4.60, 7.60, "Not because you're bad at studying."),
        (8.12, 15.20, "In 1885, Hermann Ebbinghaus tested nonsense syllables: DAX, BOK, YAT, ZIF."),
        (15.60, 21.20, "He mapped the forgetting curve. Within a day, most of it is gone."),
        (21.75, 27.00, "But here's the twist: every time you pull it OUT of your head,"),
        (27.33, 32.10, "the curve flattens. Spaced review resets your memory."),
        (32.40, 35.40, "Same study hours. Way more sticks."),
        (36.10, 39.80, "Save this for exam week, and send it to the friend who crams."),
    ]
    words = []
    for t0, t1, line in phrases:
        toks = line.split()
        step = (t1 - t0) / max(1, len(toks))
        for i, tok in enumerate(toks):
            words.append([tok, round(t0 + i * step, 3), round(t0 + (i + 0.85) * step, 3)])

    duration = 40.4
    with open(os.path.join(job_dir, "words.json"), "w", encoding="utf-8") as fh:
        json.dump(words, fh, indent=2)
    with open(os.path.join(job_dir, "sfx.json"), "w", encoding="utf-8") as fh:
        json.dump(DEMO_SFX, fh, indent=2)

    # Silent voice placeholder so mix.py layers real music + real SFX
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
         "-t", str(duration), "-q:a", "4", os.path.join(job_dir, "voice.mp3")],
        check=True,
    )
    music_path = os.path.join(KIT_DIR, "clients", "lumen-learn", "music", "character.mp3")
    sfx_dir = os.path.join(KIT_DIR, "assets", "sfx")
    subprocess.run(
        [sys.executable, os.path.join(KIT_DIR, "scripts", "mix.py"), job_dir, music_path, sfx_dir, str(duration)],
        check=True, env=_env(),
    )

    reelkit_py = os.path.join(KIT_DIR, "scripts", "reelkit.py")
    subprocess.run([sys.executable, reelkit_py, "build", job_dir, "lumen-learn", "character", str(duration)], check=True, env=_env())
    shutil.copy(os.path.join(KIT_DIR, "assets", "templates", "character.html"), os.path.join(comp_dir, "index.src.html"))
    subprocess.run([sys.executable, reelkit_py, "build", job_dir, "lumen-learn", "character", str(duration)], check=True, env=_env())

    meta = {
        "job_id": job_id,
        "client": "lumen-learn",
        "mode": "character",
        "voice_id": "offline-sample",
        "duration": duration,
        "word_count": len(words),
        "elapsed_seconds": 0,
        "has_mp4": os.path.isfile(os.path.join(job_dir, "reel.mp4")),
    }
    with open(os.path.join(job_dir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)

    if render_mp4:
        render_job_mp4(job_id)
        meta["has_mp4"] = os.path.isfile(os.path.join(job_dir, "reel.mp4"))
        with open(os.path.join(job_dir, "meta.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2)
    return meta


def main():
    if "--render-demo" in sys.argv:
        meta = run_generation("01-demo", DEMO_SCRIPT, client="lumen-learn", mode="character", is_demo=True, render_mp4=True)
        print("DEMO OK:", json.dumps(meta))
        return
    if "--seed-demo" in sys.argv:
        meta = seed_offline_demo(render_mp4=True)
        print("SEED DEMO OK:", json.dumps(meta))
        return
    port = int(os.environ.get("REEL_PORT", "8765"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Live Reel Testing Studio listening on http://127.0.0.1:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
