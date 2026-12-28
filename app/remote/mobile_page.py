"""Phone page (HTML, CSS, JS) and service worker served by the remote server.

The page is a single-file installable web app for iPhone, iPad and Android:
a live hologram canvas, telemetry, a PC control pad, chat and tasks.
"""
from __future__ import annotations

SW_JS = r"""const CACHE = 'jarvis-remote-v2';
const SHELL = ['/', '/manifest.webmanifest', '/icon.png', '/icon-192.png', '/icon-maskable.png'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin || url.pathname.startsWith('/api/')) return;
  e.respondWith(
    fetch(req).then(res => {
      const copy = res.clone();
      caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {});
      return res;
    }).catch(() => caches.match(req).then(hit => hit || caches.match('/')))
  );
});
"""

MOBILE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<meta name="theme-color" content="#03070c">
<meta name="color-scheme" content="dark">
<meta name="description" content="JARVIS MARK OMEGA on your phone: holographic link, PC control, chat, tasks and voice through your own PC.">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="JARVIS">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="apple-touch-icon" href="/icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png">
<link rel="manifest" href="/manifest.webmanifest">
<title>JARVIS Remote</title>
<style>
:root{--bg:#03070c;--panel:rgba(7,20,33,.78);--panel2:rgba(9,28,44,.72);--line:rgba(0,212,255,.24);--line2:rgba(0,212,255,.10);--cyan:#00d4ff;--ice:#8fe9ff;--txt:#dcefff;--dim:#6f8da3;--amber:#ffb020;--red:#ff4d5a;--green:#37e6a2;--mono:ui-monospace,"SF Mono","Cascadia Mono",Consolas,monospace}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{height:100%}
body{margin:0;color:var(--txt);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;min-height:100vh;min-height:100dvh;overscroll-behavior-y:contain;
  background:radial-gradient(900px 520px at 50% -8%,#0a3049 0%,rgba(4,14,24,.9) 42%,#03070c 74%),#03070c}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;
  background-image:linear-gradient(rgba(0,212,255,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(0,212,255,.05) 1px,transparent 1px);background-size:34px 34px;
  -webkit-mask-image:radial-gradient(600px 420px at 50% 0,#000 20%,transparent 85%);mask-image:radial-gradient(600px 420px at 50% 0,#000 20%,transparent 85%)}
.scan{position:fixed;inset:0;z-index:30;pointer-events:none;opacity:.5;
  background:repeating-linear-gradient(180deg,rgba(255,255,255,.02) 0 1px,transparent 1px 3px)}
header{position:sticky;top:0;z-index:8;display:flex;align-items:center;gap:10px;padding:calc(12px + env(safe-area-inset-top)) 14px 12px;
  background:linear-gradient(180deg,rgba(3,9,16,.96),rgba(3,9,16,.82) 70%,rgba(3,9,16,.55));backdrop-filter:blur(14px);border-bottom:1px solid var(--line)}
.logo{width:34px;height:34px;border-radius:50%;border:2px solid var(--cyan);box-shadow:0 0 14px rgba(0,212,255,.65),inset 0 0 10px rgba(0,212,255,.55);display:grid;place-items:center;font-size:12px;letter-spacing:.5px;color:var(--ice);font-family:var(--mono)}
.brand h1{font-size:14px;margin:0;letter-spacing:3px;font-weight:700}
.brand span{display:block;font-family:var(--mono);font-size:8.5px;letter-spacing:1.6px;color:var(--dim);margin-top:2px}
.state{margin-left:auto;font-family:var(--mono);font-size:9.5px;color:var(--dim);letter-spacing:1.4px;text-transform:uppercase;display:flex;align-items:center;gap:6px}
.state::before{content:"";width:7px;height:7px;border-radius:50%;background:#3b4c5c}
.state.on{color:var(--green)}.state.on::before{background:var(--green);box-shadow:0 0 8px var(--green)}
.state.lost{color:var(--amber)}.state.lost::before{background:var(--amber);box-shadow:0 0 8px var(--amber);animation:blink 1s infinite}
@keyframes blink{50%{opacity:.25}}
.ibtn{border:1px solid var(--cyan);background:rgba(0,212,255,.14);color:var(--ice);border-radius:9px;padding:7px 10px;font-family:var(--mono);font-size:10px;letter-spacing:1.2px;font-weight:600}
main{position:relative;z-index:1;padding:12px 12px 186px;max-width:720px;margin:0 auto}
.panel{position:relative;background:linear-gradient(180deg,var(--panel),var(--panel2));border:1px solid var(--line);border-radius:16px;padding:14px;margin-bottom:12px;
  box-shadow:0 0 0 1px rgba(0,0,0,.35),0 18px 40px -24px rgba(0,212,255,.35),inset 0 1px 0 rgba(255,255,255,.04)}
.panel::before,.panel::after{content:"";position:absolute;width:14px;height:14px;border:1.5px solid rgba(0,212,255,.55);pointer-events:none}
.panel::before{left:-1px;top:-1px;border-right:0;border-bottom:0;border-radius:16px 0 0 0}
.panel::after{right:-1px;bottom:-1px;border-left:0;border-top:0;border-radius:0 0 16px 0}
.panel h2{margin:0 0 10px;font-family:var(--mono);font-size:10.5px;letter-spacing:2.2px;color:var(--ice);text-transform:uppercase;font-weight:600;display:flex;align-items:center;gap:8px}
.panel h2::before{content:"";width:5px;height:5px;background:var(--cyan);box-shadow:0 0 8px var(--cyan);transform:rotate(45deg)}
.hero{position:relative;height:308px;border-radius:18px;overflow:hidden;margin-bottom:12px;border:1px solid var(--line);
  background:radial-gradient(360px 220px at 50% 46%,rgba(0,110,160,.35),rgba(3,10,18,.85) 70%),#030a12;
  box-shadow:0 24px 60px -30px rgba(0,212,255,.55),inset 0 0 60px rgba(0,80,120,.25)}
.hero canvas{position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;cursor:grab}
.hero::before,.hero::after{content:"";position:absolute;width:20px;height:20px;border:2px solid rgba(0,212,255,.7);z-index:2;pointer-events:none}
.hero::before{left:8px;top:8px;border-right:0;border-bottom:0;border-radius:5px 0 0 0}
.hero::after{right:8px;bottom:8px;border-left:0;border-top:0;border-radius:0 0 5px 0}
.hero .hint{position:absolute;left:26px;right:26px;bottom:9px;text-align:center;font-family:var(--mono);font-size:7.5px;letter-spacing:1.1px;color:rgba(111,141,163,.9);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none}
.hero .tag{position:absolute;left:14px;top:12px;font-family:var(--mono);font-size:9px;letter-spacing:1.8px;color:var(--dim)}
.hero .tag b{color:var(--cyan);font-weight:600}
.hero .meta{position:absolute;left:14px;right:14px;bottom:24px;display:flex;justify-content:space-between;gap:10px;font-family:var(--mono);font-size:9px;letter-spacing:1px;color:var(--dim)}
.hero .meta span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
.metric{padding:10px 10px 9px;border:1px solid var(--line2);border-radius:12px;background:linear-gradient(180deg,rgba(0,34,52,.45),rgba(3,14,24,.4))}
.metric .label{font-family:var(--mono);font-size:8.5px;letter-spacing:1.6px;color:var(--dim);text-transform:uppercase}
.metric .value{font-size:22px;font-weight:700;margin-top:3px;font-variant-numeric:tabular-nums;color:#eaf8ff;text-shadow:0 0 14px rgba(0,212,255,.35)}
.bar{height:3px;background:rgba(0,212,255,.12);border-radius:2px;margin-top:8px;overflow:hidden}
.bar>i{display:block;height:100%;background:linear-gradient(90deg,var(--cyan),var(--ice));box-shadow:0 0 8px rgba(0,212,255,.8);transition:width .4s}
.ctl-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:9px}
.ctl{display:flex;flex-direction:column;align-items:center;gap:5px;padding:11px 4px 9px;border-radius:12px;border:1px solid var(--line);background:linear-gradient(180deg,rgba(0,212,255,.12),rgba(0,212,255,.04));color:var(--ice);font-family:var(--mono);font-size:9.5px;letter-spacing:1.1px;font-weight:600}
.ctl i{font-style:normal;font-size:17px;line-height:1;filter:drop-shadow(0 0 6px rgba(0,212,255,.6))}
.ctl:active,.ctl.busy{background:rgba(0,212,255,.34);transform:scale(.97)}
.ctl.warn{border-color:rgba(255,176,32,.55);color:#ffd58a;background:linear-gradient(180deg,rgba(255,176,32,.16),rgba(255,176,32,.04))}
.openrow{display:flex;gap:8px;margin-top:10px}
.openrow input{flex:1;min-width:0;background:rgba(4,15,26,.95);border:1px solid var(--line);border-radius:11px;color:var(--txt);padding:11px 12px;font-size:16px;outline:none;font-family:inherit}
.openrow input::placeholder{color:#54748a}
.openrow button{padding:0 15px;border-radius:11px;border:1px solid var(--cyan);background:rgba(0,212,255,.18);color:var(--cyan);font-family:var(--mono);font-size:10.5px;letter-spacing:1.4px;font-weight:700}
#messages{display:flex;flex-direction:column;gap:10px;min-height:80px}
.msg{max-width:90%;padding:10px 13px;border-radius:14px;font-size:14px;line-height:1.5;white-space:pre-wrap;word-break:break-word}
.msg.user{align-self:flex-end;background:linear-gradient(135deg,#0a5a78,#083a52);border:1px solid rgba(0,212,255,.4);border-bottom-right-radius:4px;box-shadow:0 8px 24px -14px rgba(0,212,255,.6)}
.msg.assistant{align-self:flex-start;background:rgba(8,24,38,.92);border:1px solid var(--line);border-bottom-left-radius:4px}
.msg.err{border-color:rgba(255,77,90,.6);color:#ffc4c9}
.tasks .task{display:flex;align-items:center;gap:8px;padding:9px 0;border-bottom:1px solid rgba(0,212,255,.08);font-size:13px}
.tasks .task:last-child{border-bottom:0}
.pill{font-family:var(--mono);font-size:8.5px;padding:2px 7px;border-radius:20px;letter-spacing:1px;text-transform:uppercase;border:1px solid var(--line);color:var(--ice);flex:none}
.pill.completed{color:var(--green);border-color:rgba(55,230,162,.45)}
.pill.failed,.pill.cancelled{color:var(--red);border-color:rgba(255,77,90,.45)}
.pill.running{color:var(--amber);border-color:rgba(255,176,32,.45)}
.pill.paused{color:var(--dim)}
.mini{font-family:var(--mono);font-size:10.5px;color:var(--dim);margin-top:8px;line-height:1.6;letter-spacing:.3px}
.tbtn{border:1px solid var(--line);background:rgba(0,212,255,.08);color:var(--ice);border-radius:8px;padding:5px 9px;font-family:var(--mono);font-size:9.5px;margin-left:auto;flex:none}
.hidden{display:none!important}
input.pair{width:100%;padding:13px;border-radius:12px;border:1px solid var(--line);background:rgba(4,15,26,.95);color:var(--txt);font-size:20px;letter-spacing:8px;text-align:center;outline:none;margin-bottom:10px;font-family:var(--mono)}
input.pair:focus{border-color:var(--cyan);box-shadow:0 0 0 3px rgba(0,212,255,.15)}
input.pair.name{letter-spacing:0;font-size:16px;text-align:left;font-family:inherit}
button.primary{width:100%;padding:14px;border-radius:12px;border:1px solid var(--cyan);background:linear-gradient(180deg,rgba(0,212,255,.26),rgba(0,212,255,.1));color:var(--ice);font-family:var(--mono);font-size:12px;letter-spacing:2px;font-weight:700}
button.primary:active{background:rgba(0,212,255,.4)}
.netbar{position:fixed;left:0;right:0;bottom:calc(62px + env(safe-area-inset-bottom));z-index:9;background:rgba(40,26,4,.96);color:#ffcf7a;text-align:center;font-family:var(--mono);font-size:10px;letter-spacing:.6px;padding:8px 10px;border-top:1px solid rgba(255,176,32,.35);border-bottom:1px solid rgba(255,176,32,.35)}
.tabbar{position:fixed;left:0;right:0;bottom:0;z-index:12;display:flex;background:rgba(3,10,17,.96);backdrop-filter:blur(14px);border-top:1px solid var(--line);padding-bottom:env(safe-area-inset-bottom)}
.tab{flex:1;display:flex;flex-direction:column;align-items:center;gap:3px;padding:10px 0 9px;background:none;border:0;color:#5d7f96;font-family:var(--mono);font-size:9px;letter-spacing:1.6px;font-weight:600}
.tab i{font-style:normal;font-size:17px;line-height:1}
.tab.active{color:var(--cyan);text-shadow:0 0 12px rgba(0,212,255,.8)}
.tab.active i{filter:drop-shadow(0 0 8px rgba(0,212,255,.8))}
.composer{position:fixed;left:0;right:0;bottom:calc(58px + env(safe-area-inset-bottom));z-index:11;padding:8px 12px 10px;background:linear-gradient(180deg,transparent,rgba(3,9,16,.97) 30%);display:flex;gap:8px;align-items:flex-end}
.composer textarea{flex:1;resize:none;min-height:46px;max-height:120px;background:rgba(4,15,26,.96);border:1px solid var(--line);color:var(--txt);border-radius:14px;padding:12px 14px;font-size:16px;outline:none;font-family:inherit}
.composer textarea:focus{border-color:var(--cyan);box-shadow:0 0 0 3px rgba(0,212,255,.12)}
.composer button{width:46px;height:46px;border-radius:50%;border:1px solid var(--cyan);background:rgba(0,212,255,.12);color:var(--cyan);font-size:17px;display:grid;place-items:center;flex-shrink:0}
.composer button:active{background:rgba(0,212,255,.35)}
.composer button.rec{background:rgba(255,77,90,.2);border-color:var(--red);color:var(--red)}
#toasts{position:fixed;left:12px;right:12px;top:calc(64px + env(safe-area-inset-top));z-index:25;display:flex;flex-direction:column;gap:8px;pointer-events:none}
.toast{display:flex;flex-direction:column;gap:3px;padding:11px 13px;border-radius:12px;background:rgba(4,20,32,.96);border:1px solid var(--cyan);box-shadow:0 16px 40px -18px rgba(0,212,255,.7);animation:slidein .25s ease-out}
.toast b{font-family:var(--mono);font-size:9.5px;letter-spacing:1.8px;color:var(--cyan)}
.toast span{font-size:13px;color:var(--txt);line-height:1.4}
.toast.ok{border-color:var(--green)} .toast.ok b{color:var(--green)}
.toast.err{border-color:var(--red)} .toast.err b{color:var(--red)}
@keyframes slidein{from{opacity:0;transform:translateY(-8px)}to{opacity:1;transform:none}}
.sheet{position:fixed;left:0;right:0;bottom:0;z-index:26;background:#061420;border-top:1px solid var(--line);border-radius:18px 18px 0 0;padding:18px 18px calc(18px + env(safe-area-inset-bottom));box-shadow:0 -12px 40px rgba(0,0,0,.6)}
.sheet h2{margin:0 0 8px;font-family:var(--mono);font-size:11px;letter-spacing:2px;color:var(--ice)}
.steps{margin:8px 0 0;padding-left:18px;font-size:13px;line-height:1.65}
.steps b{color:var(--ice)}
</style>
</head>
<body>
<div class="scan"></div>
<header>
  <div class="logo">Ω</div>
  <div class="brand"><h1>J.A.R.V.I.S.</h1><span>JARVIS REMOTE · MARK Ω</span></div>
  <span class="state" id="conn">offline</span>
  <button class="ibtn hidden" id="installBtn">INSTALL</button>
</header>

<main>
  <section id="pairCard" class="panel hidden">
    <h2>Pair this device</h2>
    <p class="mini">On the PC open JARVIS, go to Settings → Remote Access and read the 6-digit pairing code (a QR code is next to it). Keep JARVIS on a private network such as your home Wi-Fi or Tailscale.</p>
    <input class="pair" id="code" inputmode="numeric" maxlength="6" placeholder="000000" autocomplete="one-time-code">
    <input class="pair name" id="devname" placeholder="Device name (e.g. iPhone or Galaxy)">
    <button class="primary" id="pairBtn">PAIR</button>
    <p class="mini" id="pairErr"></p>
    <p class="mini">After pairing: iPhone / iPad — Safari → Share → Add to Home Screen. Android — Chrome → ⋮ → Install app or Add to home screen.</p>
  </section>

  <div id="app" class="hidden">
    <section class="tabpage" id="page-home">
      <div class="hero">
        <canvas id="holo"></canvas>
        <span class="tag">HOLOGRAPHIC LINK · <b id="heroState">STANDBY</b></span>
        <div class="meta"><span id="heroModel">—</span><span id="heroWin"></span></div>
        <span class="hint">DRAG TO TURN · PINCH TO ZOOM · SWIPE TABS · 2× SCAN</span>
      </div>
      <div class="panel">
        <h2>Computer telemetry</h2>
        <div class="metrics">
          <div class="metric"><div class="label">CPU</div><div class="value" id="mCpu">–</div><div class="bar"><i id="bCpu" style="width:0"></i></div></div>
          <div class="metric"><div class="label">RAM</div><div class="value" id="mRam">–</div><div class="bar"><i id="bRam" style="width:0"></i></div></div>
          <div class="metric"><div class="label">GPU</div><div class="value" id="mGpu">–</div><div class="bar"><i id="bGpu" style="width:0"></i></div></div>
          <div class="metric"><div class="label">Disk</div><div class="value" id="mDisk">–</div><div class="bar"><i id="bDisk" style="width:0"></i></div></div>
        </div>
      </div>
      <div class="panel">
        <h2>PC control</h2>
        <div class="ctl-grid">
          <button class="ctl warn" data-action="lock"><i>🔒</i>LOCK PC</button>
          <button class="ctl" data-action="play_pause"><i>⏯</i>PLAY</button>
          <button class="ctl" data-action="next"><i>⏭</i>NEXT</button>
          <button class="ctl" data-action="volume_down"><i>🔉</i>VOL −</button>
          <button class="ctl" data-action="volume_up"><i>🔊</i>VOL +</button>
          <button class="ctl" data-action="mute"><i>🔇</i>MUTE</button>
        </div>
        <form class="openrow" id="openForm" autocomplete="off">
          <input id="openTarget" placeholder="Open an app on the PC (notepad, spotify…)" enterkeyhint="send">
          <button type="submit">RUN</button>
        </form>
      </div>
    </section>

    <section class="tabpage hidden" id="page-chat">
      <div class="panel">
        <h2>Conversation</h2>
        <div id="messages"></div>
      </div>
    </section>

    <section class="tabpage hidden" id="page-tasks">
      <div class="panel tasks">
        <h2>Background tasks</h2>
        <div id="tasks"><p class="mini">No tasks.</p></div>
        <p class="mini">JARVIS alerts this page (sound + message) when a task finishes.</p>
      </div>
    </section>
  </div>
</main>

<div class="netbar hidden" id="netbar">No connection to your PC. Retrying…</div>

<nav class="tabbar hidden" id="tabbar">
  <button class="tab active" data-tab="home"><i>⬡</i>BRIDGE</button>
  <button class="tab" data-tab="chat"><i>◈</i>CHAT</button>
  <button class="tab" data-tab="tasks"><i>▤</i>TASKS</button>
</nav>

<div class="composer hidden" id="composer">
  <button id="micBtn" title="Voice">🎙</button>
  <textarea id="input" rows="1" placeholder="Ask JARVIS…" enterkeyhint="send" autocapitalize="sentences"></textarea>
  <button id="sendBtn" title="Send">➤</button>
</div>

<div id="toasts"></div>

<div class="sheet hidden" id="installHelp">
  <h2 id="helpTitle">INSTALL THE APP</h2>
  <div id="helpIOS">
    <p class="mini" style="margin-top:0">On iPhone or iPad, use Safari:</p>
    <ol class="steps">
      <li>Tap the <b>Share</b> button (the square with an arrow).</li>
      <li>Scroll the menu and tap <b>Add to Home Screen</b>.</li>
      <li>Tap <b>Add</b>. JARVIS opens full screen with its own icon.</li>
    </ol>
  </div>
  <div id="helpAndroid">
    <p class="mini" style="margin-top:0">On Android, use Chrome:</p>
    <ol class="steps">
      <li>Tap the <b>⋮</b> menu at the top right.</li>
      <li>Tap <b>Install app</b> or <b>Add to Home screen</b>.</li>
      <li>Tap <b>Install</b>. JARVIS opens full screen with its own icon.</li>
    </ol>
  </div>
  <button class="primary" id="helpClose" style="margin-top:14px">GOT IT</button>
</div>

<script>
const $ = id => document.getElementById(id);
let token = localStorage.getItem('jarvis_token') || '';
let recognition = null, recording = false, statusTimer = null;
let activeTab = 'home';
let taskState = {};
const standalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => { navigator.serviceWorker.register('/sw.js').catch(() => {}); });
}

// ---------- install button ----------
let deferredPrompt = null;
window.addEventListener('beforeinstallprompt', e => {
  e.preventDefault(); deferredPrompt = e;
  if (!standalone) $('installBtn').classList.remove('hidden');
});
window.addEventListener('appinstalled', () => { deferredPrompt = null; $('installBtn').classList.add('hidden'); });
if (!standalone) $('installBtn').classList.remove('hidden');
$('installBtn').onclick = async () => {
  if (deferredPrompt) {
    deferredPrompt.prompt();
    try { await deferredPrompt.userChoice; } catch (e) {}
    deferredPrompt = null; $('installBtn').classList.add('hidden');
    return;
  }
  $('helpIOS').classList.toggle('hidden', !isIOS);
  $('helpAndroid').classList.toggle('hidden', isIOS);
  $('helpTitle').textContent = isIOS ? 'ADD TO YOUR IPHONE' : 'INSTALL ON YOUR ANDROID PHONE';
  $('installHelp').classList.remove('hidden');
};
$('helpClose').onclick = () => $('installHelp').classList.add('hidden');

// ---------- toasts + sound ----------
function toast(title, text, kind){
  const box = document.createElement('div');
  box.className = 'toast ' + (kind || '');
  const b = document.createElement('b'); b.textContent = title;
  const s = document.createElement('span'); s.textContent = text || '';
  box.appendChild(b); box.appendChild(s);
  $('toasts').appendChild(box);
  setTimeout(() => { box.style.opacity = '0'; box.style.transition = 'opacity .4s'; }, 4200);
  setTimeout(() => box.remove(), 4800);
}
let audioCtx = null;
function beep(){
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const t0 = audioCtx.currentTime;
    [0, 0.26].forEach(off => {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = 'sine'; o.frequency.value = 880;
      g.gain.setValueAtTime(0.0001, t0 + off);
      g.gain.exponentialRampToValueAtTime(0.22, t0 + off + 0.03);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + off + 0.2);
      o.connect(g).connect(audioCtx.destination);
      o.start(t0 + off); o.stop(t0 + off + 0.24);
    });
  } catch (e) {}
  try { if (navigator.vibrate) navigator.vibrate([120, 60, 120]); } catch (e) {}
}

// ---------- hologram (JARVIS-style HUD; drag to rotate, pinch to zoom, swipe to switch, double-tap to scan) ----------
const holo = $('holo');
const hctx = holo.getContext('2d');
let holoDpr = 1, holoT = 0, holoEnergy = 0.2, holoTarget = 0.2;
let holoYaw = 0.7, holoPitch = 0.0, holoVel = 0.0, holoZoom = 1, holoScan = 0;
let holoData = { cpu: null, ram: null, gpu: null, disk: null };
let holoDragging = false, lastTap = 0;

function sizeHolo(){
  const r = holo.getBoundingClientRect();
  if (!r.width || !r.height) return;
  holoDpr = Math.min(2, window.devicePixelRatio || 1);
  holo.width = Math.round(r.width * holoDpr);
  holo.height = Math.round(r.height * holoDpr);
}
let holoTick = 0;
function drawHolo(){
  if ((holoTick++ % 30) === 0) {   // the hero starts hidden, so follow its real size when it appears
    const r = holo.getBoundingClientRect();
    if (r.width && Math.round(r.width * holoDpr) !== holo.width) sizeHolo();
  }
  holoEnergy += (holoTarget - holoEnergy) * 0.05;
  if (!holoDragging) { holoYaw += 0.004 + holoVel; holoVel *= 0.94; }
  if (holoScan > 0) holoScan = Math.max(0, holoScan - 0.016);
  const w = holo.width, h = holo.height;
  if (!w || !h) { requestAnimationFrame(drawHolo); return; }
  hctx.clearRect(0, 0, w, h);
  const cx = w / 2, cy = h / 2 + 1 * holoDpr;
  const hudR = Math.min(w, h) / 2 - 13 * holoDpr;   // outer HUD ring always fits the hero
  const R = Math.min(hudR * 0.66 * holoZoom, hudR * 0.76), e = holoEnergy;
  const pulse = 0.78 + 0.22 * Math.sin(holoT * 2.1);

  // outer HUD: tick ring + four gauge arcs (CPU, RAM, GPU, DISK)
  const gr = hudR;
  hctx.save(); hctx.translate(cx, cy);
  hctx.lineWidth = 1 * holoDpr;
  for (let i = 0; i < 72; i++) {
    const a = (i / 72) * Math.PI * 2, big = i % 6 === 0;
    hctx.strokeStyle = 'rgba(0,212,255,' + (big ? 0.7 : 0.3) + ')';
    hctx.beginPath();
    hctx.moveTo(Math.cos(a) * gr, Math.sin(a) * gr);
    hctx.lineTo(Math.cos(a) * (gr + (big ? 7 : 3.5) * holoDpr), Math.sin(a) * (gr + (big ? 7 : 3.5) * holoDpr));
    hctx.stroke();
  }
  const gauges = [
    { v: holoData.cpu, off: 0, color: '#00d4ff' },
    { v: holoData.ram, off: Math.PI / 2, color: '#37e6a2' },
    { v: holoData.gpu, off: Math.PI, color: '#ffb020' },
    { v: holoData.disk, off: Math.PI * 1.5, color: '#9b8cff' }
  ];
  const span = 1.02, rad = gr - 9 * holoDpr;
  hctx.lineCap = 'round';
  gauges.forEach(g => {
    const s0 = -Math.PI / 2 + g.off - span / 2;
    hctx.lineWidth = 3 * holoDpr;
    hctx.strokeStyle = 'rgba(0,212,255,.14)';
    hctx.beginPath(); hctx.arc(0, 0, rad, s0, s0 + span); hctx.stroke();
    if (typeof g.v === 'number' && isFinite(g.v)) {
      hctx.strokeStyle = g.color; hctx.shadowColor = g.color; hctx.shadowBlur = 8 * holoDpr;
      hctx.beginPath(); hctx.arc(0, 0, rad, s0, s0 + span * Math.min(1, Math.max(0.03, g.v / 100))); hctx.stroke();
      hctx.shadowBlur = 0;
    }
  });
  // radar sweep
  hctx.rotate((holoT * (holoScan > 0 ? 3.4 : 0.9)) % (Math.PI * 2));
  for (let k = 0; k < 12; k++) {
    hctx.strokeStyle = 'rgba(0,212,255,' + (0.16 * (1 - k / 12) * (holoScan > 0 ? 2.2 : 1)) + ')';
    hctx.lineWidth = 1 * holoDpr;
    const a = -k * 0.04;
    hctx.beginPath(); hctx.moveTo(0, 0); hctx.lineTo(Math.cos(a) * gr * 0.93, Math.sin(a) * gr * 0.93); hctx.stroke();
  }
  hctx.restore();

  // core glow
  const glow = hctx.createRadialGradient(cx, cy, 0, cx, cy, R * 1.7);
  glow.addColorStop(0, 'rgba(190,246,255,' + (0.85 * e * pulse) + ')');
  glow.addColorStop(0.22, 'rgba(0,200,245,' + (0.42 * e * pulse) + ')');
  glow.addColorStop(1, 'rgba(0,160,220,0)');
  hctx.fillStyle = glow; hctx.beginPath(); hctx.arc(cx, cy, R * 1.7, 0, Math.PI * 2); hctx.fill();

  // gyroscope rings (lean with pitch, turn with yaw)
  hctx.lineWidth = 1.3 * holoDpr;
  for (let i = 0; i < 4; i++) {
    const dir = i % 2 ? -1 : 1;
    const phase = holoT * (0.25 + i * 0.08) + i * 1.37;
    const rx = R * (1.28 - i * 0.17), ry = rx * (0.3 + i * 0.09 + Math.abs(holoPitch) * 0.2);
    hctx.save(); hctx.translate(cx, cy); hctx.rotate(holoYaw * 0.3 * dir + phase * 0.35);
    hctx.strokeStyle = 'rgba(0,212,255,' + (0.62 - i * 0.1) + ')';
    hctx.beginPath(); hctx.ellipse(0, 0, rx, Math.max(2 * holoDpr, ry), 0, 0, Math.PI * 2); hctx.stroke();
    const a = phase * 1.6 + holoYaw * dir;
    hctx.fillStyle = '#c9f6ff'; hctx.shadowColor = '#00d4ff'; hctx.shadowBlur = 10 * holoDpr;
    hctx.beginPath(); hctx.arc(Math.cos(a) * rx, Math.sin(a) * ry, 2.4 * holoDpr, 0, Math.PI * 2); hctx.fill();
    hctx.restore();
  }
  // wire globe: meridians turn with yaw, latitude bands shift with pitch
  const core = R * 0.52;
  hctx.shadowColor = '#00d4ff'; hctx.shadowBlur = 12 * holoDpr; hctx.lineWidth = 1.2 * holoDpr;
  for (let k = 0; k < 8; k++) {
    const lon = holoYaw + (k / 8) * Math.PI, c = Math.cos(lon);
    hctx.strokeStyle = 'rgba(150,238,255,' + (c >= 0 ? 0.62 : 0.22) + ')';
    hctx.beginPath(); hctx.ellipse(cx, cy, Math.max(0.7, Math.abs(c) * core), core, 0, 0, Math.PI * 2); hctx.stroke();
  }
  for (let k = -3; k <= 3; k++) {
    const lat = (k / 4) * (Math.PI / 2) * 0.92 + holoPitch * 0.55;
    if (Math.abs(lat) > Math.PI / 2) continue;
    const rr = core * Math.cos(lat);
    if (rr < 1.5) continue;
    hctx.strokeStyle = 'rgba(150,238,255,' + (0.22 + 0.38 * Math.abs(Math.cos(lat))) + ')';
    hctx.beginPath(); hctx.ellipse(cx, cy + core * Math.sin(lat), rr, Math.max(1.2 * holoDpr, rr * 0.24), 0, 0, Math.PI * 2); hctx.stroke();
  }
  hctx.shadowBlur = 0;
  // scan plane + base emitter
  const sy = cy - core + ((holoT * (holoScan > 0 ? 280 : 58) * holoDpr) % (core * 2));
  const sg = hctx.createLinearGradient(0, sy, 0, sy + 16 * holoDpr);
  sg.addColorStop(0, 'rgba(0,212,255,0)'); sg.addColorStop(0.5, 'rgba(140,238,255,' + (0.3 * e + (holoScan > 0 ? 0.22 : 0)) + ')'); sg.addColorStop(1, 'rgba(0,212,255,0)');
  hctx.fillStyle = sg; hctx.fillRect(cx - core, sy, core * 2, 16 * holoDpr);
  const bg = hctx.createRadialGradient(cx, cy + R * 1.28, 0, cx, cy + R * 1.28, R * 0.8);
  bg.addColorStop(0, 'rgba(0,212,255,' + (0.55 * e) + ')'); bg.addColorStop(1, 'rgba(0,212,255,0)');
  hctx.fillStyle = bg; hctx.beginPath(); hctx.ellipse(cx, cy + R * 1.28, R * 0.8, R * 0.13, 0, 0, Math.PI * 2); hctx.fill();
  holoT += 0.016;
  requestAnimationFrame(drawHolo);
}

// touch gestures on the hologram
const pointers = new Map();
let holoPinch = 0, holoDown = null;
function pinchDist(){
  const pts = [...pointers.values()];
  return Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
}
holo.addEventListener('pointerdown', ev => {
  try { holo.setPointerCapture(ev.pointerId); } catch (e) {}
  pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
  if (pointers.size === 1) {
    holoDragging = true; holoVel = 0;
    holoDown = { x: ev.clientX, y: ev.clientY, t: performance.now() };
  } else if (pointers.size === 2) {
    holoPinch = pinchDist(); holoDown = null;
  }
});
holo.addEventListener('pointermove', ev => {
  if (!pointers.has(ev.pointerId)) return;
  const prev = pointers.get(ev.pointerId);
  const dx = ev.clientX - prev.x, dy = ev.clientY - prev.y;
  pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
  if (pointers.size === 2) {
    const d = pinchDist();
    if (holoPinch > 0 && d > 0) holoZoom = Math.min(1.45, Math.max(0.75, holoZoom * (d / holoPinch)));
    holoPinch = d;
  } else if (pointers.size === 1 && holoDragging) {
    const k = 1 / Math.max(180, holo.clientWidth);
    holoVel = dx * 4.2 * k;
    holoYaw += dx * 5.2 * k;
    holoPitch = Math.max(-0.55, Math.min(0.55, holoPitch + dy * 2.4 * k));
  }
});
function holoUp(ev){
  if (!pointers.has(ev.pointerId)) return;
  pointers.delete(ev.pointerId);
  if (pointers.size === 0) holoDragging = false;
  if (pointers.size < 2) holoPinch = 0;
  if (holoDown && ev.type === 'pointerup') {
    const dt = performance.now() - holoDown.t;
    const dx = ev.clientX - holoDown.x, dy = ev.clientY - holoDown.y;
    if (dt < 420 && Math.hypot(dx, dy) < 14) {
      const now = performance.now();
      if (now - lastTap < 340) {
        holoScan = 1.7; lastTap = 0;
        toast('HOLOGRAM', 'Scan sweep: reading PC telemetry.');
        refreshStatus();
      } else { lastTap = now; }
    } else if (dt < 380 && Math.abs(dx) > 95 && Math.abs(dy) < Math.abs(dx) * 0.32) {
      const order = ['home', 'chat', 'tasks'];
      const i = order.indexOf(activeTab);
      showTab(order[(i + (dx < 0 ? 1 : order.length - 1)) % order.length]);
    }
  }
  holoDown = null;
}
holo.addEventListener('pointerup', holoUp);
holo.addEventListener('pointercancel', holoUp);
window.addEventListener('resize', sizeHolo);
sizeHolo();
requestAnimationFrame(drawHolo);

// ---------- tabs ----------
function showTab(name){
  activeTab = name;
  document.querySelectorAll('.tabpage').forEach(p => p.classList.toggle('hidden', p.id !== 'page-' + name));
  document.querySelectorAll('.tab').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  const paired = !$('app').classList.contains('hidden');
  $('composer').classList.toggle('hidden', !(paired && name === 'chat'));
  if (name === 'home') sizeHolo();
  window.scrollTo({ top: 0 });
}
document.querySelectorAll('.tab').forEach(b => { b.onclick = () => showTab(b.dataset.tab); });

// ---------- connection ----------
function setOnline(ok){ $('netbar').classList.toggle('hidden', ok); $('conn').classList.toggle('on', ok); $('conn').classList.toggle('lost', !ok); if (!ok) $('conn').textContent = 'offline'; }
window.addEventListener('offline', () => setOnline(false));
window.addEventListener('online', () => setOnline(true));

async function api(path, opts={}){
  opts.headers = Object.assign({'Content-Type':'application/json', 'Authorization':'Bearer ' + token}, opts.headers||{});
  const res = await fetch(path, opts);
  if(res.status === 401){ logout(); throw new Error('Session expired. Pair again.'); }
  const data = await res.json().catch(()=>({}));
  if(!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
  return data;
}
function logout(){ token=''; localStorage.removeItem('jarvis_token'); showPair(); }
function showPair(){
  if (statusTimer) { clearInterval(statusTimer); statusTimer = null; }
  $('pairCard').classList.remove('hidden'); $('app').classList.add('hidden'); $('composer').classList.add('hidden');
  $('tabbar').classList.add('hidden'); $('conn').textContent='not paired'; $('conn').classList.remove('on','lost');
  holoTarget = 0.16; $('heroState').textContent = 'STANDBY';
}
function showApp(){
  $('pairCard').classList.add('hidden'); $('app').classList.remove('hidden'); $('tabbar').classList.remove('hidden');
  showTab(activeTab || 'home');
  sizeHolo();
  requestAnimationFrame(sizeHolo);
}

$('pairBtn').onclick = async () => {
  $('pairErr').textContent = '';
  try{
    const res = await fetch('/api/pair', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({code: $('code').value, name: $('devname').value || 'Phone'})});
    const data = await res.json();
    if(!res.ok) throw new Error(data.detail || 'Pairing failed');
    token = data.token; localStorage.setItem('jarvis_token', token);
    startApp();
  }catch(e){ $('pairErr').textContent = e.message; }
};

// ---------- chat ----------
function addMsg(role, text, err){
  const el = document.createElement('div');
  el.className = 'msg ' + role + (err ? ' err' : '');
  el.textContent = text;
  $('messages').appendChild(el);
  if (activeTab === 'chat') window.scrollTo({top: document.body.scrollHeight, behavior:'smooth'});
  return el;
}

// ---------- status + tasks ----------
function renderTasks(tasks){
  const box = $('tasks');
  if(!tasks.length){ box.innerHTML = '<p class="mini">No tasks.</p>'; return; }
  box.innerHTML = '';
  tasks.forEach(t => {
    const row = document.createElement('div'); row.className = 'task';
    const pill = document.createElement('span'); pill.className = 'pill ' + t.status; pill.textContent = t.status;
    const name = document.createElement('span'); name.textContent = t.title + (t.progress ? ' · ' + Math.round(t.progress) + '%' : '');
    row.appendChild(pill); row.appendChild(name);
    if(t.status === 'running' || t.status === 'paused'){
      const btn = document.createElement('button'); btn.className='tbtn'; btn.textContent = t.status === 'running' ? 'PAUSE' : 'RESUME';
      btn.onclick = async () => { try { await api('/api/tasks/' + t.id + '/' + (t.status === 'running' ? 'pause' : 'resume'), {method:'POST'}); refreshStatus(); } catch (e) { toast('TASK', e.message, 'err'); } };
      row.appendChild(btn);
    }
    box.appendChild(row);
  });
}
function checkFinished(tasks){
  const next = {};
  tasks.forEach(t => {
    next[t.id] = t.status;
    const before = taskState[t.id];
    if ((before === 'running' || before === 'paused') && ['completed', 'failed', 'cancelled'].indexOf(t.status) >= 0) {
      const good = t.status === 'completed';
      toast(good ? 'TASK COMPLETE' : 'TASK ' + t.status.toUpperCase(), t.title || ('Task #' + t.id), good ? 'ok' : 'err');
      beep();
    }
  });
  taskState = next;
}
function pct(v){ return (typeof v === 'number' && isFinite(v)) ? Math.round(v) + '%' : '–'; }
function applyStatus(s, tasks){
  $('conn').textContent = 'online'; setOnline(true);
  $('mCpu').textContent = pct(s.cpu); $('bCpu').style.width = (s.cpu||0)+'%';
  $('mRam').textContent = pct(s.ram); $('bRam').style.width = (s.ram||0)+'%';
  if(s.gpu && typeof s.gpu.util === 'number'){ $('mGpu').textContent = pct(s.gpu.util); $('bGpu').style.width = s.gpu.util+'%'; } else { $('mGpu').textContent = 'n/a'; }
  if(s.disk){ $('mDisk').textContent = pct(s.disk.percent); $('bDisk').style.width = (s.disk.percent||0)+'%'; }
  const w = s.active_window || {};
  $('heroWin').textContent = w.title ? (w.process ? w.process + ' · ' : '') + w.title : '';
  $('heroModel').textContent = s.ai && s.ai.model ? 'AI · ' + s.ai.model : 'AI · —';
  $('heroState').textContent = s.gaming_mode ? 'GAMING MODE' : 'ONLINE';
  holoData.cpu = (typeof s.cpu === 'number') ? s.cpu : null;
  holoData.ram = (typeof s.ram === 'number') ? s.ram : null;
  holoData.gpu = (s.gpu && typeof s.gpu.util === 'number') ? s.gpu.util : null;
  holoData.disk = (s.disk && typeof s.disk.percent === 'number') ? s.disk.percent : null;
  holoTarget = s.gaming_mode ? 1.0 : 0.8;
  renderTasks(tasks);
  checkFinished(tasks);
}
async function refreshStatus(){
  try{
    const s = await api('/api/status');
    let tasks = s.tasks || [];
    try { tasks = (await api('/api/tasks')).tasks || tasks; } catch (e) {}
    applyStatus(s, tasks);
  }catch(e){
    if (token) { $('conn').textContent = 'offline'; $('conn').classList.remove('on'); $('conn').classList.add('lost'); setOnline(false); $('heroState').textContent = 'LINK LOST'; holoTarget = 0.12; }
  }
}

// ---------- PC control ----------
async function control(action, value){
  try{
    const r = await api('/api/control', {method:'POST', body: JSON.stringify({action, value: value || ''})});
    toast('PC · ' + String(action).replace('_', ' ').toUpperCase(), r.message || (r.ok ? 'Done.' : 'Not allowed.'), r.ok ? 'ok' : 'err');
  }catch(e){ toast('PC · ' + String(action).toUpperCase(), e.message, 'err'); }
}
document.querySelectorAll('[data-action]').forEach(b => {
  b.onclick = async () => { b.classList.add('busy'); try { await control(b.dataset.action); } finally { setTimeout(() => b.classList.remove('busy'), 350); } };
});
$('openForm').onsubmit = e => {
  e.preventDefault();
  const v = $('openTarget').value.trim();
  if (!v) return;
  $('openTarget').value = '';
  control('open', v);
};

// ---------- send chat ----------
async function send(){
  const text = $('input').value.trim();
  if(!text) return;
  $('input').value = ''; autoGrow();
  addMsg('user', text);
  const pending = addMsg('assistant', '…');
  holoTarget = 1.0; $('heroState').textContent = 'THINKING';
  $('sendBtn').disabled = true;
  try{
    const data = await api('/api/chat', {method:'POST', body: JSON.stringify({text})});
    pending.textContent = data.reply;
  }catch(e){ pending.textContent = 'Error: ' + e.message; pending.classList.add('err'); }
  $('sendBtn').disabled = false;
  $('heroState').textContent = 'ONLINE'; holoTarget = 0.8;
  if (activeTab === 'chat') window.scrollTo({top: document.body.scrollHeight, behavior:'smooth'});
}

function autoGrow(){ const i = $('input'); i.style.height = 'auto'; i.style.height = Math.min(120, i.scrollHeight) + 'px'; }
$('input').addEventListener('input', autoGrow);
$('input').addEventListener('keydown', e => { if(e.key === 'Enter' && !e.shiftKey){ e.preventDefault(); send(); } });
$('sendBtn').onclick = send;

$('micBtn').onclick = () => {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if(!SR){ alert('Voice input is not supported by this browser. Type your message instead.'); return; }
  if(recording){ recognition.stop(); return; }
  recognition = new SR(); recognition.lang = 'en-US'; recognition.interimResults = false; recognition.maxAlternatives = 1;
  recognition.onstart = () => { recording = true; $('micBtn').classList.add('rec'); };
  recognition.onend = () => { recording = false; $('micBtn').classList.remove('rec'); };
  recognition.onerror = () => { recording = false; $('micBtn').classList.remove('rec'); };
  recognition.onresult = ev => { $('input').value = ev.results[0][0].transcript; autoGrow(); send(); };
  recognition.start();
};

async function startApp(){
  try{
    await api('/api/status');
    showApp();
    const h = await api('/api/history?limit=30');
    $('messages').innerHTML = '';
    (h.messages || []).forEach(m => addMsg(m.role === 'user' ? 'user' : 'assistant', m.content));
    refreshStatus();
    if (statusTimer) clearInterval(statusTimer);
    statusTimer = setInterval(refreshStatus, 3000);
  }catch(e){ showPair(); }
}
if(token){ startApp(); } else { showPair(); }
</script>
</body>
</html>
"""
