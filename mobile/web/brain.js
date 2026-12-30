"use strict";
/* JARVIS native core - part 2: voice, commands, the brain, computer link, gestures, boot */

/* ---------------------------------------------------------------------
   voice output (TTS) and input (STT)
   --------------------------------------------------------------------- */
function speechText(text){
  let t = String(text == null ? '' : text);
  t = t.replace(/```[\s\S]*?```/g, ' code block. ')
       .replace(/`([^`]*)`/g, '$1')
       .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
       .replace(/https?:\/\/\S+/g, 'a link')
       .replace(/[*_#>|~]/g, '')
       .replace(/\s+/g, ' ')
       .trim();
  if (t.length > 540){
    const cut = t.slice(0, 540);
    const i = Math.max(cut.lastIndexOf('. '), cut.lastIndexOf('! '), cut.lastIndexOf('? '));
    t = (i > 140 ? cut.slice(0, i + 1) : cut.trim()) + ' …';
  }
  return t;
}

function webSpeak(text){
  return new Promise(resolve => {
    try{
      const u = new SpeechSynthesisUtterance(text);
      const vs = window.speechSynthesis.getVoices() || [];
      const v = vs.find(x => /en-GB/i.test(x.lang) && /daniel|oliver|male|george|arthur/i.test(x.name))
             || vs.find(x => /en-GB/i.test(x.lang)) || vs.find(x => /^en/i.test(x.lang));
      if (v) u.voice = v;
      u.lang = v ? v.lang : 'en-GB'; u.rate = .98; u.pitch = .92; u.volume = 1;
      let done = false;
      const fin = () => { if (!done){ done = true; resolve(); } };
      u.onend = fin; u.onerror = fin;
      setTimeout(fin, Math.min(45000, 3500 + text.length * 80));
      window.speechSynthesis.speak(u);
    }catch(e){ resolve(); }
  });
}

function onSpeakEvent(on){
  S.speaking = on;
  if (on){ S.phase = 'speaking'; }
  else if (S.busy) S.phase = 'thinking';
  else S.phase = (S.awake || S.phase === 'listening') ? 'listening' : 'idle';
}
function stopSpeak(){
  S.speakSeq++;
  S.speaking = false;
  clearTimeout(sayTimer);
  if (NATIVE) ncall('stopSpeak', {}, 1500);
  try { if (window.speechSynthesis) window.speechSynthesis.cancel(); } catch(e){}
  if (S.busy) S.phase = 'thinking'; else S.phase = S.awake ? 'listening' : 'idle';
}

async function sayText(text, opts){
  opts = opts || {};
  const clean = speechText(text);
  if (!clean) return;
  const seq = ++S.speakSeq;
  const shown = clean.length > 620 ? clean.slice(0, 620) + ' …' : clean;
  setSay(shown, 0);
  if (NATIVE){
    S.speaking = true; S.phase = 'speaking';
    const r = await ncall('speak', {text: clean}, 120000);
    if (seq === S.speakSeq && !r.ok){
      hear('VOICE ENGINE: ' + String(r.error || 'not available').toUpperCase().slice(0, 60), 4200);
      await sleep(Math.min(4500, 900 + clean.length * 22));
    }
  } else if (canSpeakJS){
    S.speaking = true; S.phase = 'speaking';
    await webSpeak(clean);
  } else {
    await sleep(Math.min(5000, 1200 + clean.length * 28));
  }
  if (seq !== S.speakSeq) return;
  S.speaking = false;
  S.phase = S.busy ? 'thinking' : (S.awake ? 'listening' : 'idle');
  if (S.booted){ sayTimer = setTimeout(() => { if (!S.speaking) clearSay(); }, 2800); }
}

let sttTimer = 0, settled = null;
/* listen for a command without the name for the next few seconds, counted from now */
function stayAwake(){
  S.awake = true; S.awakeAt = performance.now(); S.phase = 'listening';
  clearTimeout(awakeTimer);
  awakeTimer = setTimeout(() => { if (S.awake && !S.busy){ S.awake = false; S.phase = S.speaking ? 'speaking' : 'idle'; } }, 9500);
}
function onStt(text, isFinal, own){
  text = String(text || '').trim();
  if (!text || S.typeOpen || !S.booted) return;
  // Some speech engines never say that a sentence is finished. When the words stop changing, it is.
  clearTimeout(sttTimer);
  const words = text.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  if (!isFinal) sttTimer = setTimeout(() => { settled = {words, at: performance.now()}; onStt(text, true, true); }, 2600);
  else if (!own){
    const late = settled && settled.words === words && performance.now() - settled.at < 5000;
    settled = null;
    if (late) return;                                  // the engine's own ending came after ours: already done
  }
  if (answerSpeech(text, isFinal)) return;
  if (promptBox){
    hear(text.toUpperCase(), 0);
    const v = isFinal ? promptBox.accept(text) : null;
    if (v) promptBox.done(v); else if (isFinal && /\b(cancel|never ?mind|stop)\b/i.test(text)) promptBox.done(null);
    return;
  }
  const w = stripWake(text);
  if (w.hasWake){
    if (S.speaking){ stopSpeak(); }
    S.awake = true; S.awakeAt = performance.now();
    clearTimeout(awakeTimer);
    awakeTimer = setTimeout(() => { if (S.awake && !S.busy){ S.awake = false; S.phase = S.speaking ? 'speaking' : 'idle'; } }, 9500);
    ripple(1); haptic('soft');
    if (w.rest){
      hear(w.rest.toUpperCase(), 0);
      S.phase = 'listening';
      if (isFinal){ S.awake = false; clearTimeout(awakeTimer); handleCommand(w.rest); }
    } else {
      S.phase = 'listening';
      if (isFinal){ hear('', 0); if (S.hello.canAsk) setSay('Yes, sir?', 2400); else sayText('Yes, sir?').then(stayAwake); }
    }
    return;
  }
  if (S.awake){
    if (performance.now() - S.awakeAt > 10000){ S.awake = false; return; }
    hear(text.toUpperCase(), 0);
    stayAwake();
    if (isFinal){
      S.awake = false; clearTimeout(awakeTimer);
      handleCommand(text);
    }
  }
}
const WAKE_RE = /\b(?:hey|ok|okay|yo|hi)?[\s,]*(?:jarvis|jervis|jarvas|jarves|javis|jarvi)\b[\s,.:;!?\-]*/i;
function stripWake(text){
  const m = WAKE_RE.exec(text);
  if (!m) return {hasWake: false, rest: ''};
  const rest = (text.slice(0, m.index) + ' ' + text.slice(m.index + m[0].length)).replace(/\s+/g, ' ').trim();
  return {hasWake: true, rest: rest};
}

async function enableListen(on){
  if (NATIVE){
    const r = await ncall('listen', {on: !!on}, 14000);
    S.listenOn = !!(on && r.ok);
    if (on && !r.ok){
      S.listenOn = false;
      hear(String(r.error || 'microphone or speech permission is needed').toUpperCase().slice(0, 70), 5200);
    }
  } else {
    webListen(!!on);
  }
}

/* web fallback so the same page also works in a desktop browser (Chrome) */
function webListen(on){
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR){ S.listenOn = false; return; }
  if (webRec){ try { webRec.onend = null; webRec.stop(); } catch(e){} webRec = null; }
  S.listenOn = !!on;
  if (!on) return;
  const start = () => {
    if (!S.listenOn || S.typeOpen) return;
    try{
      const r = new SR();
      webRec = r; r.lang = 'en-US'; r.continuous = true; r.interimResults = true; r.maxAlternatives = 1;
      r.onresult = ev => {
        let interim = '', fin = '';
        for (let i = ev.resultIndex; i < ev.results.length; i++){
          const t = ev.results[i][0].transcript;
          if (ev.results[i].isFinal) fin += t; else interim += t;
        }
        if (interim) onStt(interim, false);
        if (fin) onStt(fin, true);
      };
      r.onerror = ev => {
        if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed'){ S.listenOn = false; hear('MICROPHONE NOT ALLOWED', 4200); }
      };
      r.onend = () => { if (S.listenOn && webRec === r) setTimeout(start, 350); };
      r.start();
    }catch(e){ S.listenOn = false; }
  };
  start();
}

/* ---------------------------------------------------------------------
   local phone commands (work without the computer)
   --------------------------------------------------------------------- */
function helpText(){
  return 'Ask me for anything, sir. I can search and read the web, write reports, tables and small games, remember people and preferences, ' +
         'call, message, remind you and open your apps. ' +
         (S.token ? 'Your computer is linked, so I can also run its programs, watch your renders and ring you when they finish.' : 'Say link my computer and I can run that too.');
}

async function localIntent(text){
  const l = text.toLowerCase().replace(/[.!?]+$/g, '').replace(/\s+/g, ' ').trim();

  if (/^(stop|be quiet|quiet|shut up|silence|cancel|never ?mind|that's all)$/.test(l)){
    silenceAll(); return true;
  }
  if (/^(help|what can you do|what are you capable of|what can i say|commands)$/.test(l) || /what can you do/.test(l)){
    await sayText(helpText()); return true;
  }
  if (/^(pair|connect|link|settings|set ?up)$/.test(l) || /^(?:please )?(pair|connect|link)\b.*\b(pc|computer|laptop|mac)\b/.test(l)){
    if (S.hello.canAsk) return false;                  // this is the computer: its own brain starts phone linking
    await linkComputer(); return true;
  }
  if (/\b(scan|read)\b.*\b(qr|code)\b/.test(l) && S.hello.canScan){
    await sayText('Point the camera at the code on your computer, sir.'); ncall('scanQr'); return true;
  }
  if (/^(forget my pc|forget my computer|forget the pc|disconnect|unpair)$/.test(l)){
    if (S.token || S.base){
      S.token = ''; S.base = ''; S.online = false; S.tasksInit = false; S.pcTasks = null;
      LS.removeItem('jarvis.token'); LS.removeItem('jarvis.base'); shareLink();
      await sayText('Disconnected from your computer, sir.');
    } else await sayText('There is nothing to disconnect, sir.');
    return true;
  }
  if (S.hello.platform === 'android' && /^(allow|enable|turn on|activate) (phone|screen|app) control$/.test(l)){
    await sayText('Turn on JARVIS phone control in the list, sir, then come back.');
    await ncall('allowControl'); return true;
  }
  if (/\bgestures?\b/.test(l)){
    const off = /\b(off|stop|disable|turn off|no)\b/.test(l);
    await toggleGestures(!off); return true;
  }
  if (/what('s| is)? the time|what time is it|^time$/.test(l)){
    await sayText('It is ' + new Date().toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}) + ', sir.'); return true;
  }
  if (/what('s| is)? (the date|today)|what day is it|^date$/.test(l)){
    await sayText('Today is ' + new Date().toLocaleDateString([], {weekday: 'long', year: 'numeric', month: 'long', day: 'numeric'}) + ', sir.'); return true;
  }
  if (/\bbattery\b/.test(l)){
    if (!NATIVE){ await sayText("I can't read the battery in a browser, sir."); return true; }
    const r = await ncall('battery', {}, 5000);
    if (r.ok && r.data){
      const p = Math.round(Number(r.data.level) || 0);
      await sayText('Battery is at ' + p + ' percent' + (r.data.charging ? ' and charging' : '') + ', sir.');
    } else await sayText('I could not read the battery, sir.');
    return true;
  }
  const tm = l.match(/\b(?:set (?:a )?timer(?: for)?|timer)\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|h|hrs?)\b/);
  if (tm){
    const n = parseFloat(tm[1]);
    const unit = tm[2][0] === 'h' ? 3600 : (tm[2][0] === 'm' ? 60 : 1);
    const secs = Math.max(1, Math.round(n * unit));
    if (NATIVE && S.hello.canRemind) await ncall('remind', {text: 'Sir, your timer is done.', seconds: secs}, 6000); else setLocalTimer(secs);
    const nice = secs >= 3600 ? (secs / 3600) + (secs >= 7200 ? ' hours' : ' hour') : secs >= 60 ? (secs / 60) + (secs >= 120 ? ' minutes' : ' minute') : secs + (secs === 1 ? ' second' : ' seconds');
    await sayText('Timer set for ' + nice + ', sir.'); return true;
  }
  if (/^(turn (on|off) (the )?)?(flashlight|torch)\b/.test(l)){
    if (!NATIVE){ await sayText('The torch needs the phone app, sir.'); return true; }
    const wantOff = /\boff\b/.test(l);
    const r = await ncall('torch', {on: !wantOff}, 5000);
    if (r.ok) await sayText(wantOff ? 'Torch off, sir.' : 'Torch on, sir.');
    else await sayText(r.error || 'I could not switch the torch, sir.');
    return true;
  }
  if (!S.hello.canAsk && /^(volume|sound)\b/.test(l) || !S.hello.canAsk && /^(mute|unmute)$/.test(l)){
    const act = /unmute/.test(l) ? 'unmute' : /\bmute\b/.test(l) ? 'mute' : /\b(down|lower)\b/.test(l) ? 'down' : 'up';
    if (!NATIVE){ await sayText('Volume control needs the phone app, sir.'); return true; }
    const r = await ncall('volume', {action: act}, 5000);
    await sayText(r.ok ? (r.data && r.data.message ? r.data.message : 'Done, sir.') : (r.error || 'I could not change the volume, sir.'));
    return true;
  }
  // "call me when..." is a job, not a phone number
  const call = l.match(/^(?:call|phone|dial)\s+(?!me\b)(.+)$/);
  if (call && !S.hello.canAsk){
    const r = await runTool('call', {who: call[1].replace(/^(the|my)\s+/, '')});
    await sayText(r.message); return true;
  }
  const sc = l.match(/^(?:run|start|open|trigger)\s+(?:my\s+)?shortcut\s+(.+)$/);
  if (sc){
    const r = await ncall('shortcut', {name: text.replace(/^.*?shortcut\s+/i, '').trim()}, 7000);
    await sayText(r.ok ? 'Running your shortcut, sir.' : (r.error || 'Shortcuts are only on iPhone, iPad and Mac, sir.'));
    return true;
  }
  if (/^(open|launch|start)\s+(.+)$/.test(l) && !/\b(and|then)\b/.test(l) && !/\bon (my |the )?(pc|computer|laptop)\b/.test(l)){
    const app = text.replace(/^(open|launch|start)\s+/i, '').replace(/\s+on (my|the) phone$/i, '').trim();
    const r = await ncall('openApp', {name: app}, 6000);
    if (r.ok){
      ripple(.7);
      await sayText((r.data && r.data.message) || ('Opening ' + app + ', sir.'));
      return true;
    }
    if (!(S.token && S.base)){ await sayText(r.error || ("I can't open " + app + ' on your phone, sir.')); return true; }
    // paired: fall through and let the PC try (for example "open blender" or "open notepad")
  }
  return false;
}

function setLocalTimer(secs){
  const id = setTimeout(() => {
    S.timers = S.timers.filter(x => x !== id);
    ripple(1.2); haptic('double');
    announce('Sir, your timer is done.');
  }, secs * 1000);
  S.timers.push(id);
}

/* announcements speak one at a time, never over each other */
function announce(text){
  S.announcements.push(text);
  flushAnnouncements();
}
async function flushAnnouncements(){
  if (S.announcing) return;
  S.announcing = true;
  while (S.announcements.length){
    if (S.busy || S.speaking){ await sleep(600); continue; }
    await sayText(S.announcements.shift());
  }
  S.announcing = false;
}

/* ---------------------------------------------------------------------
   the brain: linked computer first, the device's own agent (agent.js) when standalone
   --------------------------------------------------------------------- */
async function pcChat(text){
  if (!S.base || !S.token) throw new Error('not linked');
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 170000);
  let res;
  try{
    res = await fetch(S.base + '/api/chat', {
      method: 'POST', signal: ctrl.signal,
      headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + S.token},
      body: JSON.stringify({text: text, source: 'phone'})
    });
  }catch(e){
    S.online = false;
    throw new Error(e && e.name === 'AbortError'
      ? 'The computer is taking too long, sir.'
      : 'I cannot reach your computer, sir. Check that JARVIS is running on the PC and that both devices are on the same network.');
  }finally{ clearTimeout(timer); }
  if (res.status === 401){
    S.token = ''; S.base = ''; S.online = false; LS.removeItem('jarvis.token'); LS.removeItem('jarvis.base');
    throw new Error('Your pairing with the computer expired, sir. Say link my computer to pair again.');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || ('The computer answered with error ' + res.status + ', sir.'));
  S.online = true;
  return String(data.reply || 'Done, sir.');
}

async function nativeAsk(text){
  const r = await ncall('ask', {text: text}, 180000);
  if (!r.ok) throw new Error(r.error || 'I could not reach the computer brain, sir.');
  const data = r.data || {};
  return String(data.reply || data || 'Done, sir.');
}

/* the phone thinks for itself; only jobs that live on the computer go to the computer */
const PC_JOB = /\b(pc|computer|laptop|desktop|blender|unreal|render(?:s|ing)?|rams?|exe|tasks?|jobs?|claude|code|coding|website|game|downloads?|documents?|folder|files?|browser|video i|watched|powershell|install|call me when)\b/i;
async function answer(text, alive){
  if (S.hello.platform === 'android'){ const h = await ncall('hello', {}, 2500); if (h.ok) S.hello.canControl = !!h.data.canControl; }
  if (S.hello.canAsk) return nativeAsk(text);
  if (S.token && S.base && S.online && PC_JOB.test(text) && !/\b(on|from) (my |this |the )?phone\b/i.test(text)){
    try { return await pcChat(text); } catch(e){ if (S.online) throw e; }
  }
  return agentAnswer(text, alive);
}

async function handleCommand(text, typed){
  text = String(text || '').trim();
  if (!text) return;
  hear((typed ? '' : '“') + text.toUpperCase() + (typed ? '' : '”'), 0);
  S.awake = false; clearTimeout(awakeTimer);
  const seq = ++S.cmdSeq;
  S.busy = true; S.phase = 'thinking'; ripple(.8); haptic('soft');
  // never leave the user in silence: say so when an answer takes a while
  const soon = setTimeout(() => { if (seq === S.cmdSeq && !S.speaking && !askBox) sayText('One moment, sir.'); }, 3500);
  try{
    const handled = await localIntent(text);
    if (handled) return;
    const result = await answer(text, () => seq === S.cmdSeq);
    if (seq !== S.cmdSeq) return;           // silenced or replaced while we waited
    await sayText(result);
  }catch(err){
    if (seq === S.cmdSeq) await sayText((err && err.message) ? err.message : 'Something went wrong, sir.');
  }finally{
    clearTimeout(soon);
    if (seq === S.cmdSeq){
      S.busy = false;
      S.phase = S.speaking ? 'speaking' : (S.awake ? 'listening' : 'idle');
      if (!S.speaking) flushAnnouncements();
    }
  }
}

/* ---------------------------------------------------------------------
   computer link: status poll + task-done announcements on the phone
   --------------------------------------------------------------------- */
async function pollOnce(){
  if (!S.token || !S.base || !S.booted) return;
  try{
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 7000);
    let res;
    try{
      res = await fetch(S.base + '/api/status', {signal: ctrl.signal, headers: {'Authorization': 'Bearer ' + S.token}});
    } finally { clearTimeout(timer); }
    if (res.status === 401){
      S.token = ''; S.base = ''; S.online = false; S.tasksInit = false; S.pcTasks = null; S.pcCmdId = -1;
      LS.removeItem('jarvis.token'); LS.removeItem('jarvis.base');
      announce('Your pairing with the computer expired, sir. Say link my computer to pair again.');
      return;
    }
    if (!res.ok) return;
    const data = await res.json();
    S.online = true;
    if (data.confirm && data.confirm.id && data.confirm.id !== S.lastConfirm) answerForPc(data.confirm);
    const tasks = Array.isArray(data.tasks) ? data.tasks : [];
    if (S.tasksInit && S.pcTasks){
      for (const t of tasks){
        const before = S.pcTasks[t.id];
        if ((before === 'running' || before === 'paused') && (t.status === 'completed' || t.status === 'failed' || t.status === 'cancelled')){
          const good = t.status === 'completed';
          ripple(1.1); haptic(good ? 'success' : 'double');
          announce(good ? 'Your task is complete, sir. ' + (t.title || '') : 'Your task ' + t.status + ', sir. ' + (t.title || ''));
        }
      }
    }
    const next = {}; for (const t of tasks) next[t.id] = t.status;
    S.pcTasks = next; S.tasksInit = true;
  }catch(e){
    S.online = false;
    return;
  }
  phonePoll();
}

/* the computer needs permission for something: ask here, send the answer back */
async function answerForPc(q){
  if (askBox) return;
  S.lastConfirm = q.id;
  const ok = await askYesNo('Your computer wants to: ' + q.text + '.');
  try { await fetch(S.base + '/api/confirm', {method: 'POST', headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + S.token}, body: JSON.stringify({id: q.id, ok})}); } catch(e){}
}

/* commands sent by JARVIS on the PC to this phone (say, notify, vibrate, open, call, torch, timer) */
async function phonePoll(){
  if (!S.token || !S.base) return;
  let data;
  try{
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 6000);
    let res;
    try{
      res = await fetch(S.base + '/api/phone/poll?after=' + (typeof S.pcCmdId === 'number' ? S.pcCmdId : -1), {signal: ctrl.signal, headers: {'Authorization': 'Bearer ' + S.token}});
    } finally { clearTimeout(timer); }
    if (!res.ok) return;
    data = await res.json();
  }catch(e){ return; }
  if (typeof data.cursor === 'number' && data.cursor > S.pcCmdId) S.pcCmdId = data.cursor;
  const list = Array.isArray(data.commands) ? data.commands : [];
  for (const item of list) runPcCommand(item);
}

async function runPcCommand(item){
  if (!item || typeof item !== 'object') return;
  const cmd = String(item.cmd || '');
  const a = item.args || {};
  let ok = true, result = '';
  try{
    switch (cmd){
      case 'say':
        announce(String(a.text || 'A message from your computer, sir.'));
        break;
      case 'notify':
        ripple(.9); haptic('double');
        announce(String(a.text || 'New notification from your computer, sir.'));
        break;
      case 'call': {
        const text = String(a.text || 'Your computer is finished, sir.');
        const r = S.hello.canRing ? await ncall('ring', {text, callId: item.id}, 9000) : {ok: false};
        if (!r.ok) announce(text);
        break;
      }
      case 'vibrate':
        ripple(.6); haptic(String(a.kind || 'double'));
        break;
      case 'open_url': {
        const r = await ncall('openUrl', {url: String(a.url || '')}, 6000);
        ok = r.ok; result = r.error || '';
        break;
      }
      case 'open_app': {
        const r = await ncall('openApp', {name: String(a.name || '')}, 9000);
        ok = r.ok; result = r.error || '';
        break;
      }
      case 'dial': {
        const r = await ncall('dial', {number: String(a.number || '')}, 9000);
        ok = r.ok; result = r.error || '';
        if (ok) announce((r.data && r.data.message) || 'Calling, sir.');
        break;
      }
      case 'sms': {
        const r = await ncall('sms', {number: String(a.number || ''), body: String(a.body || '')}, 9000);
        ok = r.ok; result = r.error || '';
        if (ok) announce((r.data && r.data.message) || 'Message ready, sir.');
        break;
      }
      case 'flashlight': {
        const r = await ncall('torch', {on: !!a.on}, 5000);
        ok = r.ok; result = r.error || '';
        break;
      }
      case 'timer': {
        const secs = Math.max(1, Math.min(86400, Number(a.seconds) || 60));
        setLocalTimer(secs);
        announce('Timer set for ' + secs + ' seconds on your phone, sir.');
        break;
      }
      default:
        ok = false; result = 'unknown command';
    }
  }catch(e){ ok = false; result = String((e && e.message) || e); }
  if (!ok && result) announce('Phone command failed, sir. ' + result);
  try{
    fetch(S.base + '/api/phone/ack', {
      method: 'POST', headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + S.token},
      body: JSON.stringify({id: item.id, ok: ok, result: result.slice(0, 180)})
    }).catch(() => {});
  }catch(e){}
}
setInterval(() => { if (S.booted && S.token && S.base) pollOnce(); }, 5000);

/* ---------------------------------------------------------------------
   camera hand gestures
   --------------------------------------------------------------------- */
async function toggleGestures(on){
  on = !!on;
  if (on === S.gestures && on){ await sayText('Hand gestures are already on, sir.'); return; }
  const r = await ncall('gestures', {on: on}, 9000);
  if (!r.ok){
    S.gestures = false; S.hand = null;
    await sayText(r.error || 'I could not start the camera, sir.');
    return;
  }
  S.gestures = on; if (!on) S.hand = null;
  if (on) await sayText('Hand gestures online, sir. Open palm wakes me, pinch silences me, one finger steers the hologram, swipe spins it, and a fist mutes the microphone.');
  else await sayText('Hand gestures off, sir.');
}

function onGesture(name){
  if (!S.gestures || !S.booted) return;
  if (askBox && askBox.open && (name === 'thumb_up' || name === 'thumb_down')){ haptic('success'); askBox.done(name === 'thumb_up'); return; }
  switch (name){
    case 'open_palm':
      ripple(1); haptic('soft');
      S.awake = true; S.awakeAt = performance.now();
      clearTimeout(awakeTimer);
      awakeTimer = setTimeout(() => { if (S.awake && !S.busy){ S.awake = false; S.phase = 'idle'; } }, 9500);
      S.phase = 'listening'; hear('LISTENING · SPEAK YOUR COMMAND', 2200);
      if (!S.speaking) setSay('Yes, sir?', 1800);
      break;
    case 'pinch':
      silenceAll();
      break;
    case 'fist':
      if (S.listenOn){ enableListen(false); hear('MICROPHONE MUTED · FIST TO UNMUTE', 2600); }
      else { enableListen(true); hear('MICROPHONE LIVE', 2000); }
      ripple(.6); haptic('soft');
      break;
    case 'swipe_left': spin(-2.6); ripple(.8); haptic('soft'); break;
    case 'swipe_right': spin(2.6); ripple(.8); haptic('soft'); break;
    case 'thumb_up': haptic('success'); ripple(.7); break;
    case 'thumb_down': silenceAll(); break;
  }
}

function haptic(kind){
  if (!NATIVE) return;
  ncall('haptic', {kind: kind || 'soft'}, 800);
}

/* ---------------------------------------------------------------------
   QR linking + typing (typing exists only for devices with no speech input at all)
   --------------------------------------------------------------------- */
async function onQr(text){
  const code = (String(text).match(/[?&#]pair=(\d{6})/) || [])[1], um = String(text).match(/https?:\/\/[^\s/?#]+/i);
  if (!code || !um) return sayText('That is not a JARVIS code, sir.');
  const err = await pairWith(um[0], code);
  await sayText(err || 'Linked to your computer, sir.');
}

function openType(){
  if (S.typeOpen) return;
  S.typeOpen = true;
  $('typebar').classList.remove('hidden');
  if (NATIVE) ncall('listen', {on: false});
  setTimeout(() => { try { $('typeInput').focus(); } catch(e){} }, 220);
}
function closeType(){
  S.typeOpen = false;
  $('typebar').classList.add('hidden');
  $('typeInput').value = '';
  if (S.booted && NATIVE) enableListen(true);
}
function sendTyped(){
  const v = $('typeInput').value.trim();
  closeType();
  if (v){ S.awake = false; handleCommand(v, true); }
}
$('typeSend').onclick = sendTyped;
$('typeInput').addEventListener('keydown', e => { if (e.key === 'Enter'){ e.preventDefault(); sendTyped(); } });

/* ---------------------------------------------------------------------
   loading screen + start
   --------------------------------------------------------------------- */
const BOOT_MS = 5200;

async function boot(){
  resize();
  requestAnimationFrame(frame);
  $('boot').addEventListener('pointerdown', () => { if (!S.bootDone) S.bootSkip = true; });

  // native capabilities (real answers from the device bridge)
  let hello = {platform: 'browser', device: '', canListen: false, canSpeak: canSpeakJS, canScan: false, canGestures: false};
  if (NATIVE){
    const r = await ncall('hello', {}, 2500);
    if (r.ok && r.data) hello = Object.assign(hello, r.data);
  } else {
    hello.canListen = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  }
  S.hello = hello;
  if (hello.device){
    S.device = String(hello.device).slice(0, 40);
    try { LS.setItem('jarvis.device', S.device); } catch(e){}
  }

  const lines = [
    ['CORE', (hello.platform || 'device') + (hello.device ? ' · ' + hello.device : '')],
    ['VOICE', hello.canSpeak ? 'speech online' : 'text only'],
    ['HEARING', hello.canListen ? 'always listening · wake word ready' : 'type to talk'],
    ['GESTURES', hello.canGestures ? 'camera hand tracking ready' : 'touch only'],
    ['MIND', hello.canAsk ? 'computer brain · tools ready' : (hello.canThink ? 'on-device model + free AI' : 'on-device agent · free AI')],
    ['COMPUTER', hello.canAsk ? 'this one' : ((S.token && S.base) ? 'linked' : 'say: link my computer')],
    ['CORE BUILD', 'MARK Ω ' + VERSION]
  ];
  const logEl = $('bLog');
  logEl.innerHTML = '';
  const nodes = lines.map(pair => {
    const row = document.createElement('div'); row.className = 'ln';
    const b = document.createElement('b'); b.textContent = pair[0];
    const s = document.createElement('span'); s.textContent = pair[1];
    row.appendChild(b); row.appendChild(s); logEl.appendChild(row);
    return row;
  });

  const t0 = performance.now();
  while (!S.bootSkip && performance.now() - t0 < BOOT_MS){
    let p = clamp((performance.now() - t0) / BOOT_MS, 0, 1);
    p = 1 - Math.pow(1 - p, 2.2);
    P.boot = p;
    $('bBar').style.width = (p * 100).toFixed(0) + '%';
    $('bPct').textContent = Math.round(p * 100) + '%';
    nodes.forEach((n, i) => { if (S.bootSkip || p >= (i + .35) / nodes.length) n.classList.add('on'); });
    await sleep(40);
  }
  nodes.forEach(n => n.classList.add('on'));
  P.boot = 1; $('bBar').style.width = '100%'; $('bPct').textContent = '100%';
  S.bootDone = true;
  await sleep(S.bootSkip ? 120 : 420);
  $('boot').classList.add('done');
  S.booted = true; S.phase = 'idle';
  setTimeout(() => { try { $('boot').style.display = 'none'; } catch(e){} }, 1100);
  ripple(1.1);
  haptic('double');

  // start listening (native bridge asks for microphone + speech permission itself)
  if (hello.canListen) enableListen(true);
  await sleep(650);
  const hr = new Date().getHours();
  let greeting = (hr < 12 ? 'Good morning' : hr < 18 ? 'Good afternoon' : 'Good evening') + ', sir. All systems are online.';
  if (!hello.canListen) greeting += ' I cannot hear on this device, so tap the sphere to type.';
  else if (!LS.getItem('jarvis.met')){ LS.setItem('jarvis.met', '1'); greeting += ' Say Jarvis, then anything you need. Hold the sphere to let me see your hands.'; }
  shareLink();
  sayText(greeting);
  pollOnce();
}

boot().catch(err => {
  // never leave the user on a dead loading screen
  try{
    S.booted = true; S.bootDone = true; S.phase = 'idle';
    $('boot').classList.add('done');
    setSay('JARVIS could not start fully, sir. ' + (err && err.message ? err.message : ''));
    hear('TAP TO TYPE', 0);
  }catch(e){}
});
