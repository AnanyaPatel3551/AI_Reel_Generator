#!/usr/bin/env python3
"""reel skill helper: workspace, asset preview, typed handoffs, word timings, comp build, run log.

  reelkit.py init <skill_dir>                 copy the skill into ~/reels/kit (writable) and install HyperFrames, GSAP,
                                              KaTeX, Three.js and fonts into ~/reelkit (once per session)
  reelkit.py preview <client> <mode>          render ~/reels/preview-<client>-<mode>.png showing every asset the Reel will use
  reelkit.py override <client> <kind> <file>  kind = brand | character | character_js | music_character | music_motion | sfx:<name> | logo
  reelkit.py package [out.zip]                zip the edited kit (with all overrides) as a new skill ZIP for re-upload
  reelkit.py validate <reel_dir> <step>       step = script | storyboard | words  (fails loudly)
  reelkit.py words <reel_dir> <words.json url or path>          -> words.json (audio tags removed)
  reelkit.py build <reel_dir> <client> <mode> <duration_s>      runtime files -> <reel_dir>/comp, fills __D__/__WORDS__/<!--NOVA_RIG-->
  reelkit.py log <reel_dir> <step> <seconds> <elevenlabs_credits> [note]
"""
import json, os, re, shutil, subprocess, sys, time, urllib.request
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

HOME = os.environ.get("REELKIT_NODE", os.path.expanduser("~/reelkit"))          # node_modules (HyperFrames etc.)
KIT = os.environ.get("REELKIT_KIT", os.path.expanduser("~/reels/kit"))         # writable copy of the skill folder
REELS = os.environ.get("REELKIT_REELS", os.path.expanduser("~/reels"))

# ---------- schemas ----------
class Hook(BaseModel):
    text: str
    type: str
    score: float = Field(ge=0, le=10)

class Script(BaseModel):
    topic: str
    mode: Literal["character", "motion"]
    hooks: List[Hook] = Field(min_length=5)
    chosen_hook: str
    voice_text: str
    word_count: int = Field(ge=60, le=150)
    sources: List[str] = Field(min_length=1)
    cta: str
    @field_validator("voice_text")
    @classmethod
    def has_tags(cls, v):
        if not re.search(r"\[[a-z ]+\]", v):
            raise ValueError("voice_text needs ElevenLabs emotion tags like [curious]")
        return v

class Scene(BaseModel):
    id: str
    start_word: str
    line: str
    on_screen: str
    motion: str
    text: Optional[str] = None
    sfx: List[str] = []

class Storyboard(BaseModel):
    mode: Literal["character", "motion"]
    scenes: List[Scene] = Field(min_length=4)
    diagram: str
    objects: List[str] = []
    sources: List[str] = Field(min_length=1)

# ---------- helpers ----------
def brand(client):
    with open(os.path.join(KIT, "clients", client, "brand.json"), encoding="utf-8") as fh:
        return json.load(fh)

def dur(p):
    try:
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                    capture_output=True, text=True).stdout.strip())
    except Exception:
        return 0.0

def nm(*p): return os.path.join(HOME, "node_modules", *p)

# ---------- commands ----------
def init(skill_dir):
    os.makedirs(REELS, exist_ok=True)
    if not os.path.exists(KIT):
        shutil.copytree(skill_dir, KIT, ignore=shutil.ignore_patterns(".env", ".env.*", "__pycache__", ".git", "work", "node_modules"))
    os.makedirs(HOME, exist_ok=True)
    if not os.path.exists(nm("hyperframes")):
        npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
        subprocess.run([npm_cmd, "init", "-y"], cwd=HOME, check=True, stdout=subprocess.DEVNULL)
        subprocess.run([npm_cmd, "install", "hyperframes@0.10.15", "gsap", "katex", "three",
                        "@fontsource/cabin-sketch", "@fontsource/montserrat", "@fontsource/caveat",
                        "@fontsource/instrument-serif", "@fontsource/anton", "@fontsource/inter"],
                       cwd=HOME, check=True)
    print("init ok  kit:", KIT, " node:", HOME)

def override(client, kind, f):
    c = os.path.join(KIT, "clients", client)
    os.makedirs(c, exist_ok=True)
    dest = {"brand": "brand.json", "character": "character/rig.svg", "character_js": "character/character.js",
            "music_character": "music/character.mp3", "music_motion": "music/motion.mp3", "logo": "logo" + os.path.splitext(f)[1]}.get(kind)
    if kind.startswith("sfx:"):
        dest = os.path.join("..", "..", "assets", "sfx", kind[4:] + ".mp3")
    if not dest: sys.exit("unknown kind " + kind)
    out = os.path.normpath(os.path.join(c, dest)); os.makedirs(os.path.dirname(out), exist_ok=True)
    shutil.copy(f, out)
    if kind == "brand":
        with open(out, encoding="utf-8") as fh: b = json.load(fh)
        missing = [k for k in ["name", "palette", "voice_and_tone", "elevenlabs"] if k not in b]
        if missing: print("WARNING brand.json missing:", missing)
    if kind == "character":
        with open(out, encoding="utf-8") as fh: s = fh.read()
        ids = [i for i in ["nv", "eyes", "pupils", "brows", "m0", "m1", "m2", "m3", "armR"] if f'id="{i}"' in s]
        print("character groups found:", ids, "(full rig needs nv, eyes, pupils, brows, m0-m3, armR; otherwise only body motion)")
    with open(os.path.join(KIT, ".changes"), "a", encoding="utf-8") as fh:
        fh.write(f"{client}: {kind} <- {os.path.basename(f)}\n")
    print("override saved ->", out)

def char_files(client):
    c = os.path.join(KIT, "clients", client, "character")
    rig = os.path.join(c, "rig.svg") if os.path.exists(os.path.join(c, "rig.svg")) else os.path.join(c, "nova_rig.svg")
    js = os.path.join(c, "character.js") if os.path.exists(os.path.join(c, "character.js")) else os.path.join(c, "nova.js")
    return rig, js

def preview(client, mode):
    b = brand(client); pal = b.get("palette", {}); el = b.get("elevenlabs", {})
    music = os.path.join(KIT, "clients", client, "music", f"{mode}.mp3")
    sfx_dir = os.path.join(KIT, "assets", "sfx")
    sfx = sorted(f[:-4] for f in os.listdir(sfx_dir) if f.endswith(".mp3")) if os.path.isdir(sfx_dir) else []
    logo = [f for f in os.listdir(os.path.join(KIT, "clients", client)) if f.startswith("logo")]
    pv = os.path.join(REELS, f"preview-{client}-{mode}"); shutil.rmtree(pv, ignore_errors=True); os.makedirs(os.path.join(pv, "fonts"))
    for pkg, f in [("cabin-sketch", "cabin-sketch-latin-700-normal"), ("caveat", "caveat-latin-700-normal"), ("anton", "anton-latin-400-normal"),
                   ("instrument-serif", "instrument-serif-latin-400-italic"), ("inter", "inter-latin-900-normal"), ("inter", "inter-latin-700-normal")]:
        shutil.copy(nm(f"@fontsource/{pkg}/files/{f}.woff2"), os.path.join(pv, "fonts"))
    shutil.copy(nm("gsap/dist/gsap.min.js"), pv)
    char_html = ""
    if mode == "character":
        rig, _ = char_files(client)
        rig_svg = open(rig, encoding="utf-8").read()
        char_html = f'<div class="card"><div class="lab">Character · {b.get("character",{}).get("name","")}</div><div style="width:280px;height:340px;margin:auto">{rig_svg}</div></div>'
    if logo:
        shutil.copy(os.path.join(KIT, "clients", client, logo[0]), pv)
        logo_html = f'<div class="card"><div class="lab">Logo</div><img src="{logo[0]}" style="max-width:300px;max-height:160px"></div>'
    else:
        logo_html = '<div class="card"><div class="lab">Logo</div><div class="v">none — brand name as text</div></div>'
    sw = "".join(f'<div style="text-align:center"><div style="width:120px;height:120px;border-radius:24px;background:{v};border:3px solid #ddd"></div><div class="s">{k}<br>{v}</div></div>' for k, v in pal.items())
    style = ('<div class="tile" style="background:radial-gradient(ellipse at 50% 35%,#16203a,#0B0F1A);color:#F3F1E8"><span style="font-family:Chalk;font-size:84px">CHALK HEADLINE</span><br><span style="font-family:Hand;font-size:60px;color:#FFD23F">handwritten note</span></div>'
             if mode == "character" else
             '<div class="tile" style="background:#F3F2EE;color:#0B0F1A"><span style="font-family:Serif;font-style:italic;font-size:76px">italic serif</span>&nbsp;&nbsp;<span style="font-family:Heavy;font-size:92px">HEAVY</span><br><span style="display:inline-block;background:#1F3FD1;color:#fff;border-radius:30px;padding:10px 34px;font:900 60px Inter">Sticker</span></div>')
    rows = [("Voice", f'{el.get("voice_name","?")} · model {el.get("tts_model","?")}'),
            ("Music", f'{os.path.basename(music)} · {dur(music):.0f}s' if os.path.exists(music) else "missing — will generate from brand prompt (~900 credits)"),
            ("Sound effects", ", ".join(sfx) if sfx else "missing — will generate (~17 credits each)"),
            ("Hashtags", " ".join([b.get("hashtags", {}).get("brand", "")] + b.get("hashtags", {}).get("pool", [])[:3])),
            ("Audience · tone", f'{b.get("audience","")} · {b.get("voice_and_tone","")}')]
    rows_html = "".join(f'<div class="row"><div class="lab">{k}</div><div class="v">{v}</div></div>' for k, v in rows)
    html = f"""<!doctype html><html data-resolution="portrait"><head><meta charset="UTF-8"><script src="gsap.min.js"></script><style>
@font-face{{font-family:Chalk;src:url(fonts/cabin-sketch-latin-700-normal.woff2)}}@font-face{{font-family:Hand;src:url(fonts/caveat-latin-700-normal.woff2)}}
@font-face{{font-family:Heavy;src:url(fonts/anton-latin-400-normal.woff2)}}@font-face{{font-family:Serif;font-style:italic;src:url(fonts/instrument-serif-latin-400-italic.woff2)}}
@font-face{{font-family:Inter;font-weight:900;src:url(fonts/inter-latin-900-normal.woff2)}}@font-face{{font-family:Inter;font-weight:700;src:url(fonts/inter-latin-700-normal.woff2)}}
html,body{{margin:0;width:1080px;height:1920px;background:#fff;font-family:Inter;color:#0B0F1A;overflow:hidden}}
#root{{padding:50px 60px;box-sizing:border-box;width:1080px;height:1920px;display:flex;flex-direction:column;gap:20px}}
h1{{font:900 64px Inter;margin:0}} .sub{{font:700 34px Inter;color:#666}}
.card{{border:3px solid #eee;border-radius:28px;padding:24px}} .lab{{font:900 28px Inter;letter-spacing:.08em;text-transform:uppercase;color:#888;margin-bottom:10px}}
.v{{font:700 29px/1.25 Inter}} .s{{font:700 22px Inter;margin-top:8px}} .tile{{border-radius:24px;padding:22px;text-align:center}}
.row{{display:grid;grid-template-columns:260px 1fr;gap:20px;border-bottom:2px solid #f0f0f0;padding:10px 0}}
</style></head><body><div id="root" data-composition-id="main" data-start="0" data-duration="1" data-width="1080" data-height="1920">
<h1>Assets for this Reel</h1><div class="sub">{b.get("name",client)} · {mode} mode</div>
<div class="card"><div class="lab">Colours</div><div style="display:flex;gap:22px;flex-wrap:wrap">{sw}</div></div>
<div class="card"><div class="lab">Style &amp; fonts</div>{style}</div>
<div style="display:flex;gap:26px;align-items:stretch">{char_html}{logo_html}</div>
<div class="card">{rows_html}</div></div>
<script>window.__timelines=window.__timelines||{{}};const tl=gsap.timeline({{paused:true}});tl.set({{}},{{}},1);window.__timelines["main"]=tl;</script></body></html>"""
    with open(os.path.join(pv, "index.html"), "w", encoding="utf-8") as fh: fh.write(html)
    with open(os.path.join(pv, "hyperframes.json"), "w", encoding="utf-8") as fh: json.dump({"paths": {"assets": "assets"}}, fh)
    npx_cmd = "npx.cmd" if os.name == "nt" else "npx"
    subprocess.run([npx_cmd, "hyperframes", "snapshot", pv, "--at", "0.5", "--no-end", "-o", os.path.join(pv, "snap")], cwd=HOME,
                   check=True, capture_output=True)
    shots = sorted(f for f in os.listdir(os.path.join(pv, "snap")) if f.endswith((".png", ".jpg")) and "contact" not in f)
    out = os.path.join(REELS, f"preview-{client}-{mode}.png")
    shutil.copy(os.path.join(pv, "snap", shots[0]), out) if shots else None
    print(out)

def package(out=None):
    import zipfile
    out = out or os.path.join(REELS, "reel.zip")
    changes = open(os.path.join(KIT, ".changes"), encoding="utf-8").read() if os.path.exists(os.path.join(KIT, ".changes")) else "(no changes)"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(KIT):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if f == ".changes" or f.startswith(".env") or f.endswith(".pyc"): continue
                full = os.path.join(root, f)
                z.write(full, os.path.join("reel", os.path.relpath(full, KIT)))
    assert "reel/SKILL.md" in zipfile.ZipFile(out).namelist(), "SKILL.md missing from zip"
    print("packaged", out); print("changes:\n" + changes)

def validate(reel, step):
    p = os.path.join(reel, {"script": "script.json", "storyboard": "storyboard.json", "words": "words.json"}[step])
    data = json.load(open(p, encoding="utf-8"))
    if step == "script": Script(**data)
    elif step == "storyboard": Storyboard(**data)
    else:
        assert isinstance(data, list) and len(data) > 20, "words.json too short"
        for w in data: assert len(w) == 3 and w[2] >= w[1], f"bad word {w}"
        assert all(data[i][1] <= data[i + 1][1] for i in range(len(data) - 1)), "words out of order"
    print(f"{step} ok")

def words(reel, src):
    raw = json.load(urllib.request.urlopen(src)) if src.startswith("http") else json.load(open(src, encoding="utf-8"))
    ws = raw["words"] if isinstance(raw, dict) else raw
    W = [[w["text"], round(w["start"], 3), round(w["end"], 3)] for w in ws
         if w.get("type", "word") == "word" and not w["text"].startswith("[")]
    with open(os.path.join(reel, "words.json"), "w", encoding="utf-8") as fh: json.dump(W, fh)
    print(len(W), "words, ends", W[-1][2])

def build(reel, client, mode, d):
    comp = os.path.join(reel, "comp"); os.makedirs(os.path.join(comp, "fonts"), exist_ok=True)
    shutil.copy(nm("gsap/dist/gsap.min.js"), comp)
    for f in ["katex/dist/katex.min.js", "katex/dist/katex.min.css", "three/build/three.module.js", "three/build/three.core.js"]:
        if os.path.exists(nm(f)): shutil.copy(nm(f), comp)
    jsm = os.path.join(comp, "jsm"); os.makedirs(jsm, exist_ok=True)
    for f in ["geometries/RoundedBoxGeometry.js", "environments/RoomEnvironment.js"]:
        if os.path.exists(nm("three/examples/jsm", f)): shutil.copy(nm("three/examples/jsm", f), jsm)
    if os.path.exists(nm("katex/dist/fonts")): shutil.copytree(nm("katex/dist/fonts"), os.path.join(comp, "fonts"), dirs_exist_ok=True)
    for pkg, f in [("cabin-sketch", "cabin-sketch-latin-700-normal"), ("montserrat", "montserrat-latin-900-normal"), ("montserrat", "montserrat-latin-800-normal"),
                   ("caveat", "caveat-latin-700-normal"), ("anton", "anton-latin-400-normal"), ("instrument-serif", "instrument-serif-latin-400-italic"),
                   ("instrument-serif", "instrument-serif-latin-400-normal"), ("inter", "inter-latin-700-normal"), ("inter", "inter-latin-800-normal"), ("inter", "inter-latin-900-normal")]:
        shutil.copy(nm(f"@fontsource/{pkg}/files/{f}.woff2"), os.path.join(comp, "fonts"))
    rig, js = char_files(client)
    if mode == "character": shutil.copy(js, os.path.join(comp, "nova.js"))
    for f in os.listdir(os.path.join(KIT, "clients", client)):
        if f.startswith("logo"): shutil.copy(os.path.join(KIT, "clients", client, f), comp)
    with open(os.path.join(comp, "hyperframes.json"), "w", encoding="utf-8") as fh:
        json.dump({"paths": {"assets": "assets"}, "media": {"autoProxy": True}}, fh)
    src = os.path.join(comp, "index.src.html")
    if not os.path.exists(src):
        shutil.copy(os.path.join(KIT, "assets", "templates", f"{mode}.html"), src)
        print(f"copied templates/{mode}.html -> comp/index.src.html : rewrite its scenes for this storyboard, then run build again")
        return
    h = open(src, encoding="utf-8").read().replace("__D__", str(d)).replace("__WORDS__", open(os.path.join(reel, "words.json"), encoding="utf-8").read())
    if "<!--NOVA_RIG-->" in h: h = h.replace("<!--NOVA_RIG-->", open(rig, encoding="utf-8").read())
    if os.path.exists(os.path.join(reel, "mix.wav")): shutil.copy(os.path.join(reel, "mix.wav"), comp)
    with open(os.path.join(comp, "index.html"), "w", encoding="utf-8") as fh: fh.write(h)
    print("built", os.path.join(comp, "index.html"))

def log(reel, step, secs, credits, note=""):
    p = os.path.join(reel, "run.json")
    run = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"steps": []}
    run["steps"].append({"step": step, "seconds": float(secs), "elevenlabs_credits": float(credits), "note": note,
                         "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    run["total_seconds"] = sum(s["seconds"] for s in run["steps"])
    run["total_credits"] = sum(s["elevenlabs_credits"] for s in run["steps"])
    with open(p, "w", encoding="utf-8") as fh: json.dump(run, fh, indent=2); print("logged", step)

if __name__ == "__main__":
    a = sys.argv[1:]
    cmds = {"init": lambda: init(a[1]), "preview": lambda: preview(a[1], a[2]), "override": lambda: override(a[1], a[2], a[3]), "package": lambda: package(a[1] if len(a) > 1 else None),
            "validate": lambda: validate(a[1], a[2]), "words": lambda: words(a[1], a[2]),
            "build": lambda: build(a[1], a[2], a[3], a[4]), "log": lambda: log(*a[1:])}
    cmds[a[0]]()
