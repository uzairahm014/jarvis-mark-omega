"use strict";
/* JARVIS native core - part 1: bridge, state, subtitles, the hologram, touch */
const $ = id => document.getElementById(id);
const TAU = Math.PI * 2;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const VERSION = "1.2.1";

/* ---------------------------------------------------------------------
   JS <-> native bridge
   native -> JS : window.jarvisNative(json string)
   JS -> native : window.JarvisNative.post(json string)                (Android)
                  window.webkit.messageHandlers.jarvis.postMessage(json) (iOS / macOS)
   --------------------------------------------------------------------- */
const NATIVE = !!(window.JarvisNative || (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.jarvis));
const canSpeakJS = 'speechSynthesis' in window;
let nid = 1;
const pending = new Map();

function nativeSend(obj){
  const s = JSON.stringify(obj);
  try{
    if (window.JarvisNative && window.JarvisNative.post) window.JarvisNative.post(s);
    else if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.jarvis) window.webkit.messageHandlers.jarvis.postMessage(s);
  }catch(e){}
}
function ncall(cmd, args, timeout){
  args = args || {}; timeout = timeout || 9000;
  if (!NATIVE) return Promise.resolve({ok:false, error:'No native bridge'});
  return new Promise(resolve => {
    const id = nid++;
    const timer = setTimeout(() => { if (pending.has(id)) { pending.delete(id); resolve({ok:false, error:'The phone did not answer.'}); } }, timeout);
    pending.set(id, {resolve, timer});
    nativeSend(Object.assign({cmd:cmd, id:id}, args));
  });
}
window.jarvisNative = function(s){
  let m; try { m = JSON.parse(s); } catch(e){ return; }
  if (!m || typeof m !== 'object') return;
  if (m.type === 'reply'){
    const p = pending.get(m.id);
    if (p){ clearTimeout(p.timer); pending.delete(m.id); p.resolve({ok: !!m.ok, data: m.data, error: m.error || ''}); }
    return;
  }
  if (m.type === 'stt'){ onStt(String(m.text || ''), !!m.final); return; }
  if (m.type === 'level'){ S.level = clamp(Number(m.v) || 0, 0, 1); return; }
  if (m.type === 'confirm'){ confirmForBrain(m); return; }
  if (m.type === 'announce'){ if (m.text) announce(String(m.text)); else if (askBox) askBox.done(false); return; }
  if (m.type === 'speak'){ onSpeakEvent(!!m.on); return; }
  if (m.type === 'gesture'){ onGesture(String(m.name || '')); return; }
  if (m.type === 'hand'){ S.hand = (typeof m.x === 'number') ? {x: clamp(m.x, 0, 1), y: clamp(m.y, 0, 1)} : null; return; }
  if (m.type === 'qr'){ onQr(String(m.text || '')); return; }
  if (m.type === 'listenError'){
    S.listenOn = false;
    hear(String(m.error || 'Voice input is not available').toUpperCase().slice(0, 70), 5200);
    return;
  }
  if (m.type === 'gestureError'){
    S.gestures = false; S.hand = null;
    hear('HAND GESTURES OFF');
    setSay('Hand gestures are not available, sir. ' + (m.error || ''), 4500);
    return;
  }
};

/* ---------------------------------------------------------------------
   state
   --------------------------------------------------------------------- */
const LS = window.localStorage;
const S = {
  phase: 'boot',          // boot | idle | listening | thinking | speaking
  booted: false, bootDone: false, bootSkip: false,
  base: LS.getItem('jarvis.base') || '',
  token: LS.getItem('jarvis.token') || '',
  device: LS.getItem('jarvis.device') || defaultDevice(),
  online: false,
  hello: {platform:'web', device:'', canListen:false, canSpeak:false, canScan:false, canGestures:false, canThink:false, canHttp:false, canRing:false, canRemind:false, canControl:false},
  listenOn: false, speaking: false, busy: false, awake: false, awakeAt: 0,
  gestures: false, hand: null, level: 0,
  hist: [],
  pcTasks: null, tasksInit: false, pcCmdId: -1,
  typeOpen: false, asking: false,
  cmdSeq: 0, speakSeq: 0,
  announcements: [], announcing: false,
  timers: []
};
let sayTimer = 0, hearTimer = 0, awakeTimer = 0, webRec = null;

function defaultDevice(){
  const ua = navigator.userAgent || '';
  const m = ua.match(/\((?:iPhone|iPad|Android[^;]*);?[^)]*?;\s*([^;)]+?)(?:\s+Build|\))/i);
  return (m && m[1] ? m[1].trim() : 'Phone').slice(0, 40);
}

/* subtitles: the only text on screen, fading, no boxes */
function setSay(text, hold){
  clearTimeout(sayTimer);
  const el = $('say');
  el.textContent = text || '';
  el.classList.toggle('on', !!text);
  if (text && hold){ sayTimer = setTimeout(() => { if (!S.speaking) clearSay(); }, hold); }
}
function clearSay(){ $('say').textContent = ''; $('say').classList.remove('on'); }
function hear(text, hold){
  clearTimeout(hearTimer);
  const el = $('hear');
  el.textContent = text || '';
  el.classList.toggle('on', !!text);
  if (text && hold !== 0) hearTimer = setTimeout(() => { el.textContent = ''; el.classList.remove('on'); }, hold || 3800);
}

/* ---------------------------------------------------------------------
   the hologram: one reactive blue circle on a blue background
   --------------------------------------------------------------------- */
const cv = $('holo'), ctx = cv.getContext('2d');
const GPU = typeof HoloGL !== 'undefined' && HoloGL.init($('core'));
document.body.classList.toggle('gpu', GPU);
let drewHand = false;
let W = 0, H = 0, DPR = 1, CX = 0, CY = 0, UNIT = 0;
const P = {
  t: 0, energy: .12, level: 0, boot: 0, blade: 0, bolt: 0, scan: 0, scanRot: 0,
  yaw: 0, yawBias: 0, pitch: 0, pitchBias: 0, vel: 0, zoom: 1, drag: false,
  ripples: [], parts: [], live: 0, think: 0, hx: 0, hy: 0, hs: 0, tint: [.05, .47, 1.]
};
for (let i = 0; i < 84; i++){
  P.parts.push({
    lon: Math.random() * TAU, lat: (Math.random() - .5) * 2.5,
    rad: 52 + Math.random() * 62, sp: .25 + Math.random() * .7,
    sz: .7 + Math.random() * 1.7
  });
}
function resize(){
  DPR = Math.min(2, window.devicePixelRatio || 1);
  W = cv.width = Math.max(1, Math.round(window.innerWidth * DPR));
  H = cv.height = Math.max(1, Math.round(window.innerHeight * DPR));
  CX = W / 2; CY = H * 0.44; UNIT = Math.min(W, H);
}
window.addEventListener('resize', resize);
window.addEventListener('orientationchange', () => setTimeout(resize, 250));

function ripple(strength){ P.ripples.push({r: .18, p: 0, s: strength || 1}); if (P.ripples.length > 7) P.ripples.shift(); }
function spin(v){ P.vel += v; }
function speakEnv(t){
  const a = Math.abs(Math.sin(t * 12.7) * Math.sin(t * 5.1 + 1.3) * Math.sin(t * 2.3 + .4));
  const slow = Math.sin(t * 1.7) > -.35 ? 1 : .18;
  return clamp(.18 + .82 * a * slow, 0, 1);
}

let lastTs = 0;
function frame(ts){
  const dt = Math.min(.05, (ts - lastTs) / 1000 || .016); lastTs = ts;
  P.t += dt;
  const t = P.t;
  const thinking = S.busy && !S.speaking;
  const listening = S.listenOn || S.awake;

  // real microphone level from the native bridge (quick decay between events)
  P.level += (S.level - P.level) * .35;
  S.level *= .9;

  let tgt = .30 + .05 * Math.sin(t * .9);
  if (!S.booted) tgt = .10 + .48 * P.boot;
  if (S.speaking) tgt = .72 + .28 * speakEnv(t);
  else if (thinking) tgt = .88;
  else if (listening) tgt = .52 + .38 * P.level;
  if (S.online && S.booted) tgt += .05;
  P.energy += (tgt - P.energy) * Math.min(1, dt * 4.2);

  if (!P.drag){
    P.yaw += (0.10 + (thinking ? 1.25 : 0) + (listening ? .18 : 0)) * dt + P.vel;
    P.vel *= Math.pow(.015, dt);
  }
  P.blade += (.16 + (thinking ? 1.7 : 0) + .35 * P.energy) * dt;
  P.bolt += (.4 + (thinking ? 2.2 : .5 * P.energy)) * dt;
  if (P.scan > 0){ P.scan = Math.max(0, P.scan - dt * .75); P.scanRot += dt * 5.2; }
  P.yawBias += ((S.hand ? (.5 - S.hand.x) * 2.3 : 0) - P.yawBias) * .05;
  P.pitchBias += ((S.hand ? (S.hand.y - .5) * 1.1 : 0) - P.pitchBias) * .05;

  if (GPU && HoloGL.on) drawGpu(t, dt); else draw(t, dt);
  requestAnimationFrame(frame);
}

/* colour carries the state: blue at rest, brighter cyan when listening, amber while it waits for a yes or no */
const TINTS = {rest: [.05, .47, 1.], listen: [.04, .72, 1.], think: [.20, .42, 1.], ask: [1.7, .50, .0]};
function drawGpu(t, dt){
  const w = W / DPR, h = H / DPR;
  const unit = Math.min(w, h * .72) * .285 * P.zoom, cx = w / 2, cy = h * .46;
  const lvl = (S.listenOn || S.awake) ? clamp(P.level * 1.5, 0, 1) : 0;
  const ease = Math.min(1, dt * 11);
  P.live += (clamp(lvl * (S.awake ? 1 : .55) + (S.speaking ? speakEnv(t) : 0), 0, 1) - P.live) * ease;
  P.think += ((S.busy && !S.speaking ? 1 : 0) - P.think) * Math.min(1, dt * 3);
  const want = S.asking ? TINTS.ask : (S.busy && !S.speaking) ? TINTS.think : S.awake ? TINTS.listen : TINTS.rest;
  for (let i = 0; i < 3; i++) P.tint[i] += (want[i] - P.tint[i]) * Math.min(1, dt * 4);
  if (S.hand){
    P.hx += ((S.hand.x * w - cx) / unit - P.hx) * ease; P.hy += ((cy - S.hand.y * h) / unit - P.hy) * ease;
  }
  P.hs += ((S.hand && S.gestures ? 1 : 0) - P.hs) * Math.min(1, dt * 5);
  const rip = new Float32Array(8);
  for (let i = P.ripples.length - 1; i >= 0; i--){ P.ripples[i].p += dt * .85; if (P.ripples[i].p >= 1) P.ripples.splice(i, 1); }
  P.ripples.slice(-4).forEach((r, i) => { rip[i * 2] = r.p; rip[i * 2 + 1] = r.s; });
  HoloGL.draw({w, h, dpr: DPR, cx, cy, unit, t, energy: P.energy, live: P.live, think: P.think,
    boot: S.booted ? 1 : P.boot, scan: P.scan, yaw: P.yaw + P.yawBias, pitch: clamp(P.pitch + P.pitchBias, -.85, .85),
    hand: [P.hx, P.hy, P.hs], rip, tint: P.tint}, dt);
  if (S.hand && S.gestures || drewHand){ ctx.clearRect(0, 0, W, H); drawHand(); drewHand = !!(S.hand && S.gestures); }
}

/* 2D version, only for devices without WebGL2 */
function draw(t, dt){
  ctx.clearRect(0, 0, W, H);
  if (!W || !H) return;
  const e = P.energy, boot = S.booted ? 1 : P.boot;
  const R = UNIT * 0.286 * P.zoom;
  const u = R / 100;
  const yaw = P.yaw + P.yawBias;
  const pitch = clamp(P.pitch + P.pitchBias, -.85, .85);
  const lvl = (S.listenOn || S.awake) ? clamp(P.level * 1.5, 0, 1) : 0;
  const spk = S.speaking ? speakEnv(t) : 0;
  const live = clamp(lvl + spk, 0, 1);
  const thinking = S.busy && !S.speaking;
  const pulse = .82 + .18 * Math.sin(t * 2.2);
  const grow = k => clamp(boot * 1.9 - k * .16, 0, 1);

  ctx.save();
  ctx.translate(CX, CY);
  ctx.globalCompositeOperation = 'lighter';

  // soft blue halo
  let g = ctx.createRadialGradient(0, 0, R * .08, 0, 0, R * 2.4);
  g.addColorStop(0, 'rgba(26,120,255,' + ((.26 + .22 * e) * grow(0)).toFixed(3) + ')');
  g.addColorStop(.38, 'rgba(0,100,240,' + ((.12 + .10 * e) * grow(0)).toFixed(3) + ')');
  g.addColorStop(1, 'rgba(0,40,170,0)');
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, R * 2.4, 0, TAU); ctx.fill();

  /* outer tick ring */
  const a0 = grow(0);
  if (a0 > 0){
    ctx.save(); ctx.rotate(-yaw * .22 + t * .028);
    for (let i = 0; i < 96; i++){
      const a = i / 96 * TAU, big = i % 8 === 0;
      ctx.strokeStyle = 'rgba(140,230,255,' + ((big ? .82 : .30) * a0).toFixed(3) + ')';
      ctx.lineWidth = Math.max(1, (big ? 2.1 : 1.1) * u);
      const r1 = 137 * u, r2 = r1 + (big ? 8 : 3.6) * u;
      ctx.beginPath(); ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1); ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2); ctx.stroke();
    }
    ctx.restore();
  }

  /* three bright arcs turning one way */
  const a1 = grow(1);
  if (a1 > 0){
    ctx.save(); ctx.rotate(yaw * .38 + t * .16);
    ctx.lineCap = 'round';
    ctx.shadowColor = '#00b8ff'; ctx.shadowBlur = 14 * u;
    ctx.strokeStyle = 'rgba(86,212,255,' + (.9 * a1).toFixed(3) + ')';
    ctx.lineWidth = 5.2 * u;
    for (let k = 0; k < 3; k++){
      const s = k * TAU / 3;
      ctx.beginPath(); ctx.arc(0, 0, 123 * u, s, s + 1.5); ctx.stroke();
    }
    ctx.restore();
  }
  /* six thin arcs turning the other way */
  if (a1 > 0){
    ctx.save(); ctx.rotate(-yaw * .3 - t * .30);
    ctx.lineCap = 'round';
    ctx.strokeStyle = 'rgba(170,240,255,' + (.62 * a1).toFixed(3) + ')';
    ctx.lineWidth = 2.1 * u;
    for (let k = 0; k < 6; k++){
      const s = k * TAU / 6 + .2;
      ctx.beginPath(); ctx.arc(0, 0, 113 * u, s, s + .42); ctx.stroke();
    }
    ctx.restore();
  }

  /* gyroscope ellipses with traveling light comets */
  const a2 = grow(2);
  if (a2 > 0){
    for (let i = 0; i < 3; i++){
      const dir = i % 2 ? -1 : 1;
      const rx = (101 - i * 12) * u;
      const flat = .22 + i * .055 + Math.abs(pitch) * .28 + .16 * live;
      const ry = Math.max(2 * DPR, rx * flat);
      const rot = yaw * .42 * dir + t * .22 * dir + i * 1.1 + pitch * .25;
      ctx.save(); ctx.rotate(rot);
      ctx.strokeStyle = 'rgba(96,214,255,' + ((.55 - i * .09) * a2).toFixed(3) + ')';
      ctx.lineWidth = Math.max(1, 1.7 * u);
      ctx.beginPath(); ctx.ellipse(0, 0, rx, ry, 0, 0, TAU); ctx.stroke();
      const phases = [t * (.85 + i * .3) * dir + i * 2.1, t * (.55 + i * .17) * -dir + i * .7];
      for (let n = 0; n < 2; n++){
        const base = phases[n];
        for (let k = 0; k < 6; k++){
          const a = base - k * .085 * dir;
          ctx.fillStyle = 'rgba(210,250,255,' + ((1 - k / 6) * .95 * a2).toFixed(3) + ')';
          ctx.beginPath(); ctx.arc(Math.cos(a) * rx, Math.sin(a) * ry, Math.max(.6, (3.1 - k * .42) * u), 0, TAU); ctx.fill();
        }
      }
      ctx.restore();
    }
  }

  /* plasma petals: curved blades spiralling out of the core */
  const a3 = grow(3);
  if (a3 > 0){
    ctx.save();
    ctx.shadowColor = '#00a8ff'; ctx.shadowBlur = 9 * u;
    ctx.lineCap = 'round';
    for (let i = 0; i < 11; i++){
      const a = P.blade + i * TAU / 11;
      const ix = Math.cos(a) * 33 * u, iy = Math.sin(a) * 33 * u;
      const cx1 = Math.cos(a + .44) * 84 * u, cy1 = Math.sin(a + .44) * 84 * u;
      const ox = Math.cos(a + .84) * 103 * u, oy = Math.sin(a + .84) * 103 * u;
      const lg = ctx.createLinearGradient(ix, iy, ox, oy);
      lg.addColorStop(0, 'rgba(0,170,255,0)');
      lg.addColorStop(.45, 'rgba(60,205,255,' + ((.30 + .28 * e) * a3).toFixed(3) + ')');
      lg.addColorStop(1, 'rgba(150,238,255,' + ((.52 + .34 * e) * a3).toFixed(3) + ')');
      ctx.strokeStyle = lg;
      ctx.lineWidth = Math.max(1, (2.1 + 1.4 * e + .8 * live) * u);
      ctx.beginPath(); ctx.moveTo(ix, iy); ctx.quadraticCurveTo(cx1, cy1, ox, oy); ctx.stroke();
    }
    ctx.restore();
  }

  /* inner band, dots and inner arcs */
  const a4 = grow(4);
  if (a4 > 0){
    ctx.strokeStyle = 'rgba(130,228,255,' + (.42 * a4).toFixed(3) + ')';
    ctx.lineWidth = Math.max(1, 1.3 * u);
    ctx.beginPath(); ctx.arc(0, 0, 57 * u, 0, TAU); ctx.stroke();
    ctx.save(); ctx.rotate(-P.blade * 1.5);
    ctx.fillStyle = 'rgba(190,244,255,' + (.7 * a4).toFixed(3) + ')';
    for (let i = 0; i < 24; i++){
      const a = i * TAU / 24;
      ctx.beginPath(); ctx.arc(Math.cos(a) * 57 * u, Math.sin(a) * 57 * u, Math.max(1, (i % 3 === 0 ? 1.9 : 1.0) * u), 0, TAU); ctx.fill();
    }
    ctx.restore();
    ctx.save(); ctx.rotate(P.blade * 1.9);
    ctx.lineCap = 'round';
    ctx.shadowColor = '#00b0ff'; ctx.shadowBlur = 8 * u;
    ctx.strokeStyle = 'rgba(110,225,255,' + (.75 * a4).toFixed(3) + ')';
    ctx.lineWidth = 2.8 * u;
    for (let k = 0; k < 3; k++){
      const s = k * TAU / 3 + .35;
      ctx.beginPath(); ctx.arc(0, 0, 65 * u, s, s + .78); ctx.stroke();
    }
    ctx.restore();
  }

  /* audio-reactive ring of ticks (real mic level + speech envelope) */
  const amp = clamp(lvl + spk * .9, 0, 1);
  if (a4 > 0 && S.booted){
    ctx.save();
    ctx.rotate(yaw * .15 + Math.sin(t * .7) * .15);
    ctx.strokeStyle = 'rgba(150,236,255,' + ((.22 + .68 * amp) * a4).toFixed(3) + ')';
    ctx.lineWidth = Math.max(1, 1.5 * u);
    ctx.lineCap = 'round';
    ctx.beginPath();
    for (let i = 0; i < 72; i++){
      const a = i / 72 * TAU;
      const wave = Math.abs(Math.sin(i * 12.9898 + t * 8.5) * Math.sin(i * 3.7 + t * 3.1));
      const len = (1.8 + amp * 25 * Math.pow(wave, 1.6)) * u;
      const r1 = 131 * u, r2 = r1 + len;
      ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
      ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
    }
    ctx.stroke();
    ctx.restore();
  }

  /* plasma core */
  const rc = 44 * u * (.84 + .16 * pulse + .26 * live + .05 * e);
  g = ctx.createRadialGradient(0, 0, 0, 0, 0, rc);
  g.addColorStop(0, 'rgba(244,254,255,.98)');
  g.addColorStop(.15, 'rgba(184,244,255,.93)');
  g.addColorStop(.36, 'rgba(36,186,255,.62)');
  g.addColorStop(.66, 'rgba(0,104,250,.30)');
  g.addColorStop(1, 'rgba(0,50,190,0)');
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, rc, 0, TAU); ctx.fill();

  /* plasma bolts out of the core */
  const a5 = grow(5);
  if (a5 > 0){
    ctx.save();
    ctx.shadowColor = '#40c8ff'; ctx.shadowBlur = 10 * u;
    ctx.lineWidth = Math.max(1, 1.5 * u);
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    const bolts = 7;
    for (let i = 0; i < bolts; i++){
      const baseA = P.bolt + i * TAU / bolts + Math.sin(t * 2.7 + i * 1.9) * .28;
      const reach = (26 + 20 * Math.abs(Math.sin(i * 9.7 + Math.floor(t * 10) * 2.3))) * u;
      ctx.strokeStyle = 'rgba(175,242,255,' + ((.16 + .58 * e + .3 * live) * a5).toFixed(3) + ')';
      ctx.beginPath();
      let px = Math.cos(baseA) * 11 * u, py = Math.sin(baseA) * 11 * u;
      ctx.moveTo(px, py);
      const steps = 6;
      for (let s = 1; s <= steps; s++){
        const r = 11 * u + (reach * s / steps);
        const jitter = (Math.random() - .5) * 7 * u * (s / steps);
        const a = baseA + (Math.random() - .5) * .22 + s * .035;
        px = Math.cos(a) * r + jitter; py = Math.sin(a) * r + jitter * .8;
        ctx.lineTo(px, py);
      }
      ctx.stroke();
    }
    ctx.restore();
  }
  /* hot inner core */
  const a6 = grow(6);
  if (a6 > 0){
    const rc2 = 15 * u * (1 + .25 * live + .12 * pulse);
    g = ctx.createRadialGradient(0, 0, 0, 0, 0, rc2 * 2.4);
    g.addColorStop(0, 'rgba(255,255,255,' + (.98 * a6).toFixed(3) + ')');
    g.addColorStop(.28, 'rgba(190,246,255,' + (.85 * a6).toFixed(3) + ')');
    g.addColorStop(1, 'rgba(0,170,255,0)');
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, rc2 * 2.4, 0, TAU); ctx.fill();
    ctx.strokeStyle = 'rgba(230,252,255,' + (.6 * a6).toFixed(3) + ')';
    ctx.lineWidth = Math.max(1, 1.3 * u);
    ctx.beginPath(); ctx.arc(0, 0, 31 * u * (1 + .08 * live), 0, TAU); ctx.stroke();
  }

  /* orbiting particles around a sphere (turn with yaw, tilt with pitch) */
  const a7 = grow(7);
  if (a7 > 0){
    for (let i = 0; i < P.parts.length; i++){
      const p = P.parts[i];
      const a = p.lon + t * p.sp * (.35 + e * 1.5);
      const cl = Math.cos(p.lat);
      const x = cl * Math.sin(a), y0 = Math.sin(p.lat), z = cl * Math.cos(a);
      const cy_ = Math.cos(yaw), sy_ = Math.sin(yaw);
      const x1 = x * cy_ + z * sy_, z1 = -x * sy_ + z * cy_;
      const cp = Math.cos(pitch), sp_ = Math.sin(pitch);
      const y2 = y0 * cp - z1 * sp_, z2 = y0 * sp_ + z1 * cp;
      const depth = clamp((z2 + 1) / 2, 0, 1);
      const px = x1 * p.rad * u, py = y2 * p.rad * u;
      const al = (.10 + .72 * depth) * (.45 + .55 * e) * a7;
      ctx.fillStyle = 'rgba(170,238,255,' + al.toFixed(3) + ')';
      ctx.beginPath(); ctx.arc(px, py, Math.max(.6, p.sz * (.55 + .65 * depth) * u * .85), 0, TAU); ctx.fill();
    }
  }

  /* listening / speaking halo and orbit dots */
  if (a7 > 0 && (S.listenOn || S.awake || S.speaking)){
    const halo = S.speaking ? 145 + 4 * Math.sin(t * 9) : 146 + 3 * Math.sin(t * 3.2);
    ctx.strokeStyle = 'rgba(120,228,255,' + ((S.speaking ? .42 : .30) * a7 * (.7 + .5 * live)).toFixed(3) + ')';
    ctx.lineWidth = Math.max(1, 1.8 * u);
    ctx.beginPath(); ctx.arc(0, 0, halo * u, 0, TAU); ctx.stroke();
    ctx.fillStyle = 'rgba(210,250,255,' + (.85 * a7).toFixed(3) + ')';
    for (let k = 0; k < 3; k++){
      const a = t * (S.speaking ? 2.4 : 1.1) + k * TAU / 3;
      ctx.beginPath(); ctx.arc(Math.cos(a) * 152 * u, Math.sin(a) * 152 * u, Math.max(1, 2.6 * u), 0, TAU); ctx.fill();
    }
  }

  /* thinking: fast inner orbit dots */
  if (thinking){
    ctx.fillStyle = 'rgba(220,250,255,.9)';
    for (let k = 0; k < 3; k++){
      const a = -t * 4.2 + k * TAU / 3;
      ctx.beginPath(); ctx.arc(Math.cos(a) * 79 * u, Math.sin(a) * 79 * u, 3.4 * u, 0, TAU); ctx.fill();
    }
  }

  /* scan sweep (double tap) */
  if (P.scan > 0){
    ctx.save();
    for (let k = 0; k < 18; k++){
      const a = P.scanRot - k * .055;
      ctx.strokeStyle = 'rgba(140,236,255,' + ((1 - k / 18) * .30 * P.scan).toFixed(3) + ')';
      ctx.lineWidth = Math.max(1, (2.2 - k * .08) * u);
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(a) * 141 * u, Math.sin(a) * 141 * u); ctx.stroke();
    }
    ctx.restore();
  }

  /* expanding ripples */
  for (let i = P.ripples.length - 1; i >= 0; i--){
    const rp = P.ripples[i];
    rp.p += dt * 1.15;
    if (rp.p >= 1){ P.ripples.splice(i, 1); continue; }
    const rr = (18 + rp.p * 132) * u;
    ctx.strokeStyle = 'rgba(150,238,255,' + ((1 - rp.p) * (1 - rp.p) * .75 * rp.s).toFixed(3) + ')';
    ctx.lineWidth = Math.max(1, (4.2 * (1 - rp.p) + .8) * u);
    ctx.beginPath(); ctx.arc(0, 0, rr, 0, TAU); ctx.stroke();
    if (rp.s > .8){
      ctx.strokeStyle = 'rgba(90,215,255,' + ((1 - rp.p) * .30).toFixed(3) + ')';
      ctx.beginPath(); ctx.arc(0, 0, rr * .86, 0, TAU); ctx.stroke();
    }
  }

  ctx.restore();
  drawHand();
}

/* hand-tracking reticle (camera gestures) */
function drawHand(){
  if (S.hand && S.gestures){
    const hx = S.hand.x * W, hy = S.hand.y * H;
    const rs = 26 * DPR;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.strokeStyle = 'rgba(170,240,255,.85)';
    ctx.lineWidth = 1.7 * DPR;
    ctx.shadowColor = '#00c8ff'; ctx.shadowBlur = 16 * DPR;
    ctx.beginPath(); ctx.arc(hx, hy, rs, 0, TAU); ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(hx - rs - 10 * DPR, hy); ctx.lineTo(hx - rs + 8 * DPR, hy);
    ctx.moveTo(hx + rs - 8 * DPR, hy); ctx.lineTo(hx + rs + 10 * DPR, hy);
    ctx.moveTo(hx, hy - rs - 10 * DPR); ctx.lineTo(hx, hy - rs + 8 * DPR);
    ctx.moveTo(hx, hy + rs - 8 * DPR); ctx.lineTo(hx, hy + rs + 10 * DPR);
    ctx.stroke();
    ctx.fillStyle = 'rgba(220,250,255,.9)';
    ctx.beginPath(); ctx.arc(hx, hy, 2.6 * DPR, 0, TAU); ctx.fill();
    ctx.restore();
  }
}

/* ---------------------------------------------------------------------
   touch gestures on the hologram
   tap = talk now · double tap = scan · swipe up = talk · swipe sideways = spin
   swipe down = silence · long press = hand gestures on/off
   --------------------------------------------------------------------- */
const pointers = new Map();
let pinchD = 0, downInfo = null, lastTap = 0, longTimer = 0, movedFar = false;

function pinchDist(){ const p = [...pointers.values()]; return Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y); }
function cancelLong(){ clearTimeout(longTimer); longTimer = 0; }

cv.addEventListener('pointerdown', ev => {
  if (S.typeOpen) return;
  try { cv.setPointerCapture(ev.pointerId); } catch(e){}
  pointers.set(ev.pointerId, {x: ev.clientX, y: ev.clientY});
  if (pointers.size === 1){
    P.drag = true; P.vel = 0; movedFar = false;
    downInfo = {x: ev.clientX, y: ev.clientY, t: performance.now()};
    cancelLong();
    longTimer = setTimeout(() => {
      if (downInfo && !movedFar){ downInfo = null; toggleGestures(!S.gestures); }
    }, 680);
  } else if (pointers.size === 2){
    pinchD = pinchDist(); downInfo = null; cancelLong();
  }
});
cv.addEventListener('pointermove', ev => {
  if (!pointers.has(ev.pointerId)) return;
  const prev = pointers.get(ev.pointerId);
  const dx = ev.clientX - prev.x, dy = ev.clientY - prev.y;
  pointers.set(ev.pointerId, {x: ev.clientX, y: ev.clientY});
  if (pointers.size === 2){
    const d = pinchDist();
    if (pinchD > 0 && d > 0) P.zoom = clamp(P.zoom * (d / pinchD), .72, 1.5);
    pinchD = d; movedFar = true; cancelLong();
  } else if (pointers.size === 1 && P.drag){
    P.yaw += dx * .0065;
    P.pitch = clamp(P.pitch + dy * .0038, -.62, .62);
    P.vel = clamp(dx * .0011, -.06, .06);
    if (downInfo && Math.hypot(ev.clientX - downInfo.x, ev.clientY - downInfo.y) > 12){ movedFar = true; cancelLong(); }
  }
});
function pointerUp(ev){
  if (!pointers.has(ev.pointerId)) return;
  pointers.delete(ev.pointerId);
  if (pointers.size === 0){ P.drag = false; cancelLong(); }
  if (pointers.size < 2) pinchD = 0;
  if (downInfo && ev.type === 'pointerup' && !movedFar && !S.typeOpen){
    const dt = performance.now() - downInfo.t;
    const dx = ev.clientX - downInfo.x, dy = ev.clientY - downInfo.y;
    if (dt < 420 && Math.hypot(dx, dy) < 14){
      const now = performance.now();
      if (now - lastTap < 340){
        lastTap = 0; doScan();
      } else {
        lastTap = now;
        setTimeout(() => { if (lastTap && performance.now() - lastTap >= 330){ lastTap = 0; tapTalk(); } }, 345);
      }
    } else if (dt < 420 && Math.abs(dy) > 68 && Math.abs(dy) > Math.abs(dx) * 1.4){
      if (dy < 0) tapTalk(); else silenceAll();
    } else if (dt < 420 && Math.abs(dx) > 95 && Math.abs(dx) > Math.abs(dy) * 1.6){
      spin(dx < 0 ? -2.4 : 2.4); ripple(.7); haptic('soft');
    }
  }
  downInfo = null;
}
cv.addEventListener('pointerup', pointerUp);
cv.addEventListener('pointercancel', pointerUp);

function tapTalk(){
  ripple(.85); haptic('soft');
  if (!S.booted) return;
  if (S.speaking){ silenceAll(); return; }
  if (!S.listenOn){
    // no speech input at all: typing; otherwise a tap turns the microphone back on
    if (!S.hello.canListen) openType(); else enableListen(true);
    return;
  }
  S.awake = true; S.awakeAt = performance.now();
  S.phase = 'listening';
  clearTimeout(awakeTimer);
  awakeTimer = setTimeout(() => { if (S.awake && !S.busy){ S.awake = false; S.phase = S.speaking ? 'speaking' : 'idle'; } }, 9000);
  hear('LISTENING', 1500);
}
function doScan(){
  P.scan = 1; ripple(1); haptic('soft');
  hear(S.token ? 'SCANNING YOUR COMPUTER' : 'SCANNING', 1800);
  pollOnce();
}
function silenceAll(){
  S.cmdSeq++;
  if (askBox) askBox.done(false);
  if (promptBox) promptBox.done(null);
  if (S.busy){ S.busy = false; if (!S.speaking && S.phase === 'thinking') S.phase = 'idle'; }
  stopSpeak();
  ripple(.5);
  hear('SILENCED', 1400);
}

cv.addEventListener('wheel', ev => {
  ev.preventDefault();
  P.zoom = clamp(P.zoom * (ev.deltaY > 0 ? .94 : 1.06), .72, 1.5);
}, {passive: false});
