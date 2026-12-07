---
name: reel
description: Make a finished 9:16 Instagram Reel from one topic for a brand client, with a retention-first script, ElevenLabs voice, music and SFX, HyperFrames animation, captions and hashtags. Use for /reel "TOPIC" --mode character or motion.
---

# /reel — topic in, finished Reel out

Usage: `/reel "<topic>" --mode character|motion [--client lumen-learn]` (default client: lumen-learn)

**Needs:** code execution, the **ElevenLabs connector** (the user's own account and credits), and `elevenlabsusercontent.com` allowed in Settings → Capabilities so audio files can be downloaded. No API keys.

This skill folder holds everything else:
```
reel/
├── SKILL.md
├── scripts/reelkit.py    setup, asset preview, overrides, schemas, word timings, build, run log
├── scripts/mix.py        voice + ducked music + timed SFX -> mix.wav at about -14 LUFS
├── assets/templates/     character.html (dark chalkboard + character), motion.html (light editorial)
├── assets/sfx/           whoosh, pop, ding, chalk, riser, glitch (shared)
└── clients/<client>/     brand.json, character/ (rig svg + js), music/character.mp3, music/motion.mp3, optional logo.*
```

Steps and files (each step reads the previous file, so any step can be re-run alone):
```
0 assets      -> preview PNG, user confirms
1 script      -> script.json        (validated)
2 storyboard  -> storyboard.json    (validated)
3 voice       -> voice.mp3 + words.json + mix.wav
4 render      -> comp/index.html -> reel.mp4
5 caption     -> post.txt
every step    -> run.json  (seconds + ElevenLabs credits)
```
`R` below means `python3 ~/reels/kit/scripts/reelkit.py`.

## 0. Setup, then confirm the assets with the user

0. **Check requirements first, and stop with a clear message if one is missing (nothing generated, no credits spent):**
   - **ElevenLabs connector:** look for the `creative_generate_speech` tool (load it with ToolSearch if it's deferred). If it isn't available, tell the user: "This skill needs the ElevenLabs connector for voice, music and sound effects. Please connect ElevenLabs in your connector settings, then run /reel again." If SearchMcpRegistry and SuggestConnectors are available, show the ElevenLabs connector card too.
   - **Downloads:** `curl -s -D - -o /dev/null https://elevenlabsusercontent.com | head -3`. The site's own `403` at its root is normal and means it is reachable. It is **blocked** only if the output says `agent proxy` / `no rule or network setting allows this host`, or curl can't connect. If blocked, tell the user to add `elevenlabsusercontent.com` under Settings → Capabilities (allowed domains), then continue once it works.
   - **Mode:** if the user didn't say character or motion, ask which one.
1. `python3 <this skill's base directory>/scripts/reelkit.py init <this skill's base directory>`. This copies the skill to `~/reels/kit` (writable) and installs HyperFrames 0.10.15, GSAP, KaTeX, Three.js and fonts into `~/reelkit`. Run it once per session.
2. `R preview <client> <mode>` renders `~/reels/preview-<client>-<mode>.png`: colours, the style and fonts for this mode, the character (character mode), the logo, voice, music, sound effects, hashtags, audience and tone.
3. **Show the preview to the user (SendUserFile) and ask one question before doing anything else:** "These are the assets I'll use for this Reel. Shall I go ahead with them, or do you want to change any? You can attach a new brand.json, character SVG, logo, music track or sound effect, or name a different ElevenLabs voice. You can also attach custom graphics you'd like animated."
   - If they attach files, save each with `R override <client> <kind> <file>` (kinds: `brand`, `character`, `character_js`, `logo`, `music_character`, `music_motion`, `sfx:<name>`). For a different voice, set `elevenlabs.voice_id` and `voice_name` in the brand file, picking the ID with `creative_list_voices`. Re-run `R preview` and show it again until they confirm.
   - **Character SVG rules:** full animation needs groups with the ids `nv` (whole body), `eyes`, `pupils`, `brows`, `m0` (closed mouth), `m1`, `m2`, `m3` (open mouth shapes) and `armR` (pointing arm). `R override` lists which ones it found. If any are missing, say so: the character will then only bob, bounce and squash, without lip-sync or gestures.
   - A new client: `R override <newclient> brand <file>` creates `clients/<newclient>/`. The brand file needs `name, what, audience, voice_and_tone, palette, character, hard_mode, elevenlabs{tts_model, voice_id, voice_name, music{character, motion}, sfx{...}}, hashtags{brand, pool}`. Use `clients/lumen-learn/brand.json` as the example.
   - Custom graphics they attach go into the Reel's `comp/` folder, and the storyboard builds scenes around them.
   - If the user doesn't reply (unattended run), go ahead with the shown assets and say so in the final message.

## 1. Script — the most important step (retention)

- **Hook, 0–3 s, at most 12 words.** Write 5 hooks of different types (contrarian, pain callout, curiosity gap, mistake callout, question). Score each 0–10 for scroll-stopping power and brand fit, and keep the best one. No "hey guys", no intro.
- **Stakes, 3–7 s:** why this matters to *this* viewer right now.
- **Value, 7–30 s:** 2–3 beats, one idea per sentence, a concrete example rather than a definition. Put one **open loop** around 40% ("but here's the twist most people miss…") and the **payoff around 60–70%**, landing on a visual reveal.
- **CTA, last 3–5 s:** ask for a **save or a send** ("send this to the friend who crams"). Instagram rewards sends and saves more than likes. Loop it back to the hook when you can.
- **Length:** 30–45 s ≈ 90–110 words, written to be spoken, in the brand's voice and tone.
- **Fact-check:** web-search every claim, number and study, and keep the sources. Soften anything you can't verify. Never invent a statistic.
- **Emotion tags (ElevenLabs v3):** put a tag where the delivery changes, not on every sentence: `[curious]` on the hook, `[surprised]` or `[intrigued]` on the reveal, `[excited]` on the payoff, `[warmly]` on the CTA. Use `[pause]` and `...` for beats and CAPITALS for one stressed word.

Write `script.json` (`topic, mode, hooks[{text,type,score}], chosen_hook, voice_text, word_count, sources[], cta`), then run `R validate <dir> script`. Work in `~/reels/<NN-slug>/`.

## 2. Storyboard

Split the script into 6–8 scenes (`id, start_word, line, on_screen, motion, text, sfx[]`). Tie every reveal to a spoken word: diagrams draw on the word that names them, numbers count up on the number, stamps slam on the stressed word. Change the visual every 2–3 s.
- **Hard mode** (from `brand.json`; for Lumen Learn: at least one live diagram or equation built in time with the voice, using SVG path drawing or KaTeX). Name it in `diagram`.
- **3D objects are built in code, never with an image API:** Three.js (`MeshPhysicalMaterial` with clearcoat, `RoundedBoxGeometry`, `RoomEnvironment` + PMREM, soft hemisphere + key light) for hero objects, or layered SVG with gradients, a highlight and a soft shadow for simple props.
- **Safe zones:** keep key text below y = 260 and above y = 1500 on the 1080×1920 frame.

Write `storyboard.json`, then run `R validate <dir> storyboard`.

## 3. Voice, music, sound effects (ElevenLabs connector)

- `creative_create_flow` once per session, and reuse its `flow_id`.
- Voice: `creative_generate_speech` with `model_id` = brand `tts_model` (eleven_v3), `voice_id` from the brand, the tagged `voice_text`, and **`generations_count: 1`**. Never call it twice for the same line.
- Download the MP3 with `curl` from `preview_url` (`creative_get_generations`) to `voice.mp3`.
- Word timings: `creative_transcribe_audio` with `connect_from` set to the speech node. Then run `R words <dir> "<words_download_url>"` and `R validate <dir> words`.
- **Music and SFX come from the skill folder.** Generate new ones only if a file is missing, using the brand's prompts and `generations_count: 1`.
- `sfx.json`: `[["whoosh", 4.55, -9], ...]` (name, seconds, dB). Use whoosh on scene changes, pop on reveals, ding on numbers or checkmarks, riser into the twist, glitch on the stressed word, and chalk while drawing.
- `python3 ~/reels/kit/scripts/mix.py <dir> ~/reels/kit/clients/<client>/music/<mode>.mp3 ~/reels/kit/assets/sfx <duration>` (duration = last word end + ~1.3 s).
- Log each generation's `credit_costs` with `R log`.
- **Never show the voice, music or SFX to the user on their own.** The user sees the finished Reel only.

## 4. Render (HyperFrames)

1. `R build <dir> <client> <mode> <duration>` copies `templates/<mode>.html` to `comp/index.src.html`. Rewrite the scenes for this storyboard, keeping the root `data-composition-id="main"`, the `<audio src="mix.wav">` clip, the `__D__` / `__WORDS__` placeholders, the captions block and `window.__timelines["main"]`. Run `build` again to produce `comp/index.html`.
2. **Character mode:** dark chalkboard look. Keep `<!--NOVA_RIG-->` inside `#nova` (the client's character is injected there) and call `novaAnimate(tl, W, D, {gestures:[[t,"point"],...]})`. Gestures: point, pointHigh, tap, rest, jump, shake, surprised, happy, think, look, center, excited. Lip-sync, blinks and idle motion are automatic.
3. **Motion mode:** light editorial look with paper, a faint grid, iridescent blobs, italic serif + heavy condensed + Inter 900, blur-in words, a blue sticker with a bouncing ball, objects in a dotted ring, count-ups, gradient bars with an arrow, a dashed selection box and sparkle stars. No character. The template's `<img src="img/…">` tags are placeholders: replace every one with an object built in code.
4. Three.js: `<script type="importmap">{"imports":{"three":"./three.module.js"}}</script>`, add-ons from `./jsm/…`, and draw only from the timeline: `tl.eventCallback("onUpdate", () => draw(tl.time()))`. Never use `requestAnimationFrame`.
5. From `comp/`: `npx --prefix ~/reelkit hyperframes snapshot . --at <6–10 busiest moments> --no-end -o ../snaps`, then look at the contact sheet. Fix overflowing text (nothing wider than 1000 px), overlaps and anything in the safe zones.
6. `npx --prefix ~/reelkit hyperframes render -o ../reel.mp4 --quiet`. Check with `ffprobe` (1080×1920, 30 fps, h264 + aac, duration = D) and loudness about -14 LUFS.

## 5. Caption and hashtags (post.txt)

- **Line 1 = the hook, under about 55 characters** (Reels show only the first line before "…more"). Tease it; don't repeat the voiceover.
- **Body, 2–4 short lines:** the takeaway with the search phrases the audience actually types. Instagram indexes caption text, on-screen text and the spoken words.
- **CTA:** save or send. Add a comment prompt only if the brand will really follow up.
- **Source line** when a study is cited.
- **Hashtags: 3–5 only** (Instagram's limit is 5): 1 brand tag, 2–3 specific topic tags, at most 1 broad tag. Put them in the caption.
- Also write **alt text** (one sentence with the main keyword) and **cover text** (3–5 words). Use 1–3 emojis, and never "link in bio" unless there is one.

## 6. What to show the user, in this order

1. **The Reel:** `SendUserFile` with `reel.mp4`, preceded by one short line at most.
2. **Caption and hashtags** in one code block, then the alt text and cover text.
3. **The script with emotions:** the voiceover as spoken with each emotion tag in **bold**, plus the chosen hook and the sources.
4. **Cost breakdown** from `run.json`:

| Item | Credits | ≈ ₹ |
|---|---|---|
| Voiceover | … | … |
| Word timings | … | … |
| Music / SFX (only if newly made) | … | … |
| **Total** | … | … |

Convert with the latest ElevenLabs estimate in the session (about ₹1.75 per 100 credits) and give the total time taken. Code, rendering and 3D objects are free.

Log any manual fix after the first render in `~/reels/EDITS.md`.

## 7. Offer to make asset changes permanent

Changes made with `R override` (or by editing files in `~/reels/kit`, including this SKILL.md) last only for this session, because the uploaded skill is read-only and the workspace is cleared afterwards. So, **if anything was changed in this session**, end with one line:

"You changed <list from ~/reels/kit/.changes>. Want me to make these permanent? I'll give you an updated skill ZIP to upload."

If they say yes:
1. `R package` → `~/reels/reel.zip` (the whole edited kit with the top folder `reel/`, the layout Claude needs).
2. Send it with `SendUserFile`, with this instruction: "Go to Customize → Skills, remove or replace the old reel (or lumen-reel) skill, then + → Create skill → Upload a skill and choose this ZIP." Then mention that the next `/reel` will use the new assets by default.

If nothing was changed, skip this step.
