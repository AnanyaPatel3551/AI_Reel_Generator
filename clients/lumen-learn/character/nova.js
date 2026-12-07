/* Nova character animation helper — shared by every character-mode Reel.
 * Needs the rig SVG (nova_rig.svg) inlined inside an element (default #nova) and GSAP.
 *
 * novaAnimate(tl, W, D, opts)
 *   tl   : the paused GSAP master timeline
 *   W    : word timings [[text, start, end], ...]
 *   D    : total duration (s)
 *   opts : { gestures: [[t, name], ...] }  names: point, pointHigh, rest, jump, shake, think,
 *          surprised, happy, look (pupils up-right), center, excited
 */
function novaAnimate(tl, W, D, opts = {}) {
  const q = s => document.querySelector("#nova " + s);
  const nv = q("#nv"), arm = q("#armR"), eyes = q("#eyes"), pupils = q("#pupils"), brows = q("#brows");
  const M = [q("#m0"), q("#m1"), q("#m2"), q("#m3")];
  const ARM = "1232 1140", EYE = "1023 834", FOOT = "1023 1560";

  // entrance
  tl.fromTo("#nova", { y: 500, opacity: 0 }, { y: 0, opacity: 1, duration: 0.5, ease: "back.out(1.5)" }, 0);
  // idle bob + breathing squash (finite repeats so the timeline length stays fixed)
  tl.to(nv, { y: -14, duration: 1.2, ease: "sine.inOut", yoyo: true, repeat: Math.floor((D - 0.6) / 1.2) }, 0.6);
  tl.to(nv, { scaleY: 1.02, scaleX: 0.99, svgOrigin: FOOT, duration: 0.6, ease: "sine.inOut", yoyo: true, repeat: Math.floor(D / 0.6) }, 0);
  // natural blinks, roughly every 2.5–4 s
  let t = 1.7, k = 0;
  while (t < D - 0.3) {
    tl.to(eyes, { scaleY: 0.08, svgOrigin: EYE, duration: 0.06 }, t);
    tl.to(eyes, { scaleY: 1, svgOrigin: EYE, duration: 0.09 }, t + 0.09);
    t += [3.1, 2.4, 3.8, 2.9, 3.4][k++ % 5];
  }
  // lip-sync: choose a mouth shape per word from its vowels and length
  const shape = w => /oo|ou|ow|o$|^o|u/i.test(w) ? 3 : (w.length > 5 ? 2 : 1);
  const show = (i, at) => M.forEach((m, j) => tl.set(m, { opacity: j === i ? 1 : 0 }, at));
  show(0, 0);
  W.forEach(([w, a, b], i) => {
    const len = b - a, s = shape(w.replace(/[^a-z]/gi, ""));
    show(s, a);
    if (len > 0.32) { show(1, a + len * 0.45); show(s === 3 ? 3 : 2, a + len * 0.7); }
    const next = W[i + 1];
    if (!next || next[1] - b > 0.12) show(0, b);
  });

  // gestures
  const G = {
    point:     t => tl.to(arm, { rotation: -9, svgOrigin: ARM, duration: 0.3, ease: "back.out(2)" }, t),
    pointHigh: t => tl.to(arm, { rotation: -14, svgOrigin: ARM, duration: 0.3, ease: "back.out(2)" }, t),
    rest:      t => tl.to(arm, { rotation: 0, svgOrigin: ARM, duration: 0.35, ease: "power2.out" }, t),
    tap:       t => { tl.to(arm, { rotation: -13, svgOrigin: ARM, duration: 0.12 }, t); tl.to(arm, { rotation: -4, svgOrigin: ARM, duration: 0.14 }, t + 0.12); },
    jump:      t => { tl.to("#nova", { y: -70, duration: 0.22, ease: "power2.out", yoyo: true, repeat: 1 }, t);
                      tl.fromTo(nv, { scaleY: 0.9, scaleX: 1.06, svgOrigin: FOOT }, { scaleY: 1, scaleX: 1, svgOrigin: FOOT, duration: 0.3, ease: "back.out(3)" }, t); },
    shake:     t => tl.to(nv, { rotation: 4, svgOrigin: FOOT, duration: 0.1, yoyo: true, repeat: 3, ease: "sine.inOut" }, t),
    surprised: t => { tl.to(brows, { y: -24, duration: 0.15 }, t); tl.to(eyes, { scale: 1.08, svgOrigin: EYE, duration: 0.15 }, t); },
    happy:     t => { tl.to(brows, { y: -10, duration: 0.2 }, t); tl.to(eyes, { scale: 1, svgOrigin: EYE, duration: 0.2 }, t); },
    think:     t => { tl.to(brows, { y: 6, rotation: -4, svgOrigin: EYE, duration: 0.2 }, t); tl.to(pupils, { x: -12, y: -14, duration: 0.25 }, t); },
    look:      t => tl.to(pupils, { x: 14, y: -12, duration: 0.25 }, t),
    center:    t => { tl.to(pupils, { x: 0, y: 0, duration: 0.25 }, t); tl.to(brows, { y: 0, rotation: 0, svgOrigin: EYE, duration: 0.25 }, t); tl.to(eyes, { scale: 1, svgOrigin: EYE, duration: 0.2 }, t); },
    excited:   t => { G.jump(t); G.surprised(t); G.pointHigh(t + 0.05); },
  };
  (opts.gestures || []).forEach(([t, name]) => G[name] && G[name](t));
}
