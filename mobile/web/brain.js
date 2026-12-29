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

function onStt(text, isFinal){
  text = String(text || '').trim();
  if (!text || S.pairOpen || S.typeOpen || !S.booted) return;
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
      if (isFinal){ hear('', 0); setSay('Yes, sir?', 2400); }
    }
    return;
  }
  if (S.awake){
    if (performance.now() - S.awakeAt > 10000){ S.awake = false; return; }
    hear(text.toUpperCase(), 0);
    S.phase = 'listening';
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
    if (!S.listenOn || S.pairOpen || S.typeOpen) return;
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
  return 'Say Jarvis, then ask anything. On the phone: open an app, call or text a number, run a shortcut, ' +
         'set a timer, torch, battery, volume, hand gestures on or off, pair my PC. ' +
         'With your computer linked I can list and run tasks, open apps, research, write files, reports and code, ' +
         'trade on MetaTrader, drive Blender or Unreal Engine, and more.';
}

async function localIntent(text){
  const l = text.toLowerCase().replace(/[.!?]+$/g, '').replace(/\s+/g, ' ').trim();

  if (/^(stop|be quiet|quiet|shut up|silence|cancel|never ?mind|that's all)$/.test(l)){
    silenceAll(); return true;
  }
  if (/^(help|what can you do|what are you capable of|what can i say|commands)$/.test(l) || /what can you do/.test(l)){
    await sayText(helpText()); return true;
  }
  if (/^(pair|pair my pc|pair my computer|pair device|pair this phone|connect|connect to my pc|connect to my computer|link my pc|settings|setup|set up)$/.test(l)
      || /\b(pair|connect|link)\b.*\b(pc|computer)\b/.test(l)){
    openPair(); return true;
  }
  if (/\b(scan|read)\b.*\b(qr|code)\b/.test(l)){
    if (S.hello.canScan){ await sayText('Point the camera at the code on your computer, sir.'); ncall('scanQr'); }
    else { openPair(); hear('ENTER THE CODE MANUALLY', 3000); await sayText('Scanning is not available here, sir. Type the link and code from your computer.'); }
    return true;
  }
  if (/^(forget my pc|forget my computer|forget the pc|disconnect|unpair)$/.test(l)){
    if (S.token || S.base){
      S.token = ''; S.base = ''; S.online = false; S.tasksInit = false; S.pcTasks = null;
      LS.removeItem('jarvis.token'); LS.removeItem('jarvis.base');
      await sayText('Disconnected from your computer, sir.');
    } else await sayText('There is nothing to disconnect, sir.');
    return true;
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
  const tm = l.match(/\b(?:set (?:a )?timer(?: for)?|timer|remind me in)\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|h|hrs?)\b/);
  if (tm){
    const n = parseFloat(tm[1]);
    const unit = tm[2][0] === 'h' ? 3600 : (tm[2][0] === 'm' ? 60 : 1);
    const secs = Math.max(1, Math.round(n * unit));
    setLocalTimer(secs);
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
  if (/^(volume|sound)\b/.test(l) || /^(mute|unmute)$/.test(l)){
    const act = /unmute/.test(l) ? 'unmute' : /\bmute\b/.test(l) ? 'mute' : /\b(down|lower)\b/.test(l) ? 'down' : 'up';
    if (!NATIVE){ await sayText('Volume control needs the phone app, sir.'); return true; }
    const r = await ncall('volume', {action: act}, 5000);
    await sayText(r.ok ? (r.data && r.data.message ? r.data.message : 'Done, sir.') : (r.error || 'I could not change the volume, sir.'));
    return true;
  }
  const call = l.match(/^(?:call|phone|dial)\s+(.+)$/);
  if (call){
    const raw = call[1].replace(/^the\s+/, '');
    const digits = raw.replace(/[^\d+]/g, '');
    if (digits.replace(/\D/g, '').length >= 3){
      const r = await ncall('dial', {number: digits}, 9000);
      await sayText(r.ok ? ((r.data && r.data.message) || 'Calling now, sir.') : (r.error || 'I could not start the call, sir.'));
    } else {
      await sayText("I can call phone numbers, sir. Give me the number, or make a shortcut for " + raw + ' and ask me to run it.');
    }
    return true;
  }
  const msg = l.match(/^(?:text|sms|message|send (?:a )?(?:text|message)(?: to)?)\s+(.+)$/);
  if (msg){
    const body0 = msg[1];
    const num = body0.match(/(\+?\d[\d\s\-()]{4,}\d)/);
    if (num){
      const number = num[1].replace(/[^\d+]/g, '');
      const rest = body0.slice(num.index + num[1].length).replace(/^[\s,:]+/, '').replace(/^(saying|that|about|with|to say)\s+/i, '').trim();
      if (!NATIVE){ await sayText('Messages need the phone app, sir.'); return true; }
      const r = await ncall('sms', {number: number, body: rest}, 7000);
      await sayText(r.ok ? (rest ? 'Message ready, sir. Press send.' : 'Message ready, sir.') : (r.error || 'I could not open messages, sir.'));
    } else {
      await sayText('Give me the phone number to message, sir.');
    }
    return true;
  }
  const sc = l.match(/^(?:run|start|open|trigger)\s+(?:my\s+)?shortcut\s+(.+)$/);
  if (sc){
    const r = await ncall('shortcut', {name: text.replace(/^.*?shortcut\s+/i, '').trim()}, 7000);
    await sayText(r.ok ? 'Running your shortcut, sir.' : (r.error || 'Shortcuts are only on iPhone, iPad and Mac, sir.'));
    return true;
  }
  if (/^(open|launch|start)\s+(.+)$/.test(l) && !/\bon (my |the )?(pc|computer|laptop)\b/.test(l)){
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
  if (/^(type|keyboard|write)$/.test(l)){ openType(); return true; }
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
   the brain: linked computer first, free public AI when standalone
   --------------------------------------------------------------------- */
const FREE_SYSTEM = "You are JARVIS, a calm, witty British AI butler and personal assistant. Address the user as 'sir'. " +
  "Reply in at most two short spoken sentences. No lists, no markdown, no emoji. Be accurate; if you do not know, say so briefly.";

async function freeAnswer(text){
  S.hist.push({role: 'user', text: text});
  if (S.hist.length > 10) S.hist = S.hist.slice(-10);
  const convo = S.hist.map(m => (m.role === 'user' ? 'User: ' : 'Jarvis: ') + m.text).join('\n');
  const url = 'https://text.pollinations.ai/' + encodeURIComponent(convo) + '?model=openai&system=' + encodeURIComponent(FREE_SYSTEM);
  let res;
  try{
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 50000);
    try { res = await fetch(url, {signal: ctrl.signal, headers: {'Accept': 'text/plain'}}); }
    finally { clearTimeout(timer); }
  }catch(e){
    S.hist.pop();
    throw new Error('I cannot reach the free AI service, sir. Check the internet connection.');
  }
  if (res.status === 402 || res.status === 429){
    S.hist.pop();
    throw new Error('My free AI link is cooling down, sir. The public free service allows one answer every 45 seconds. Try again shortly, or say pair my PC for the full brain.');
  }
  if (!res.ok){
    S.hist.pop();
    throw new Error('The free AI service answered with error ' + res.status + ', sir.');
  }
  let reply = (await res.text()).trim();
  reply = reply.replace(/^(jarvis|assistant)\s*:\s*/i, '').replace(/^["']|["']$/g, '').trim();
  if (!reply) reply = 'I did not get a usable answer, sir.';
  S.hist.push({role: 'assistant', text: reply});
  S.hist = S.hist.slice(-10);
  return reply;
}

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
    throw new Error('Your pairing with the computer expired, sir. Say pair my PC to link again.');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || ('The computer answered with error ' + res.status + ', sir.'));
  S.online = true;
  return String(data.reply || 'Done, sir.');
}

async function handleCommand(text, typed){
  text = String(text || '').trim();
  if (!text) return;
  hear((typed ? '' : '“') + text.toUpperCase() + (typed ? '' : '”'), 0);
  S.awake = false; clearTimeout(awakeTimer);
  const seq = ++S.cmdSeq;
  S.busy = true; S.phase = 'thinking'; ripple(.8); haptic('soft');
  try{
    const handled = await localIntent(text);
    if (handled) return;
    const result = (S.token && S.base) ? await pcChat(text) : await freeAnswer(text);
    if (seq !== S.cmdSeq) return;           // silenced or replaced while we waited
    await sayText(result);
  }catch(err){
    if (seq === S.cmdSeq) await sayText((err && err.message) ? err.message : 'Something went wrong, sir.');
  }finally{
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
      announce('Your pairing with the computer expired, sir. Say pair my PC to link again.');
      return;
    }
    if (!res.ok) return;
    const data = await res.json();
    S.online = true;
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
setInterval(() => { if (S.booted && S.token && S.base && !S.pairOpen) pollOnce(); }, 5000);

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
   pairing overlay + typing fallback
   --------------------------------------------------------------------- */
function openPair(){
  if (S.pairOpen) return;
  S.pairOpen = true;
  $('pUrl').value = S.base || '';
  $('pCode').value = '';
  $('pErr').textContent = '';
  $('pScan').classList.toggle('hidden', !S.hello.canScan);
  $('pair').classList.remove('hidden');
  hear('', 0); clearSay();
  if (NATIVE) ncall('listen', {on: false});
  setTimeout(() => { try { (S.base ? $('pCode') : $('pUrl')).focus(); } catch(e){} }, 250);
}
function closePair(){
  S.pairOpen = false;
  $('pair').classList.add('hidden');
  if (S.booted && NATIVE) enableListen(true);
}
async function pairNow(){
  $('pErr').textContent = '';
  let url = $('pUrl').value.trim().replace(/\/+$/, '');
  const code = $('pCode').value.trim();
  if (!url){ $('pErr').textContent = 'Type the phone link shown in JARVIS on the PC.'; return; }
  if (!/^https?:\/\//i.test(url)) url = 'http://' + url;
  if (!/^\d{6}$/.test(code)){ $('pErr').textContent = 'Type the 6-digit pairing code from the PC.'; return; }
  $('pGo').disabled = true;
  try{
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 10000);
    let res;
    try{
      res = await fetch(url + '/api/pair', {
        method: 'POST', signal: ctrl.signal, headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({code: code, name: S.device || 'Phone'})
      });
    }catch(e){
      throw new Error(e && e.name === 'AbortError' ? 'The computer did not answer. Check the link and Wi-Fi.' : 'Cannot reach that address. Check the link and that JARVIS is running on the PC.');
    }finally{ clearTimeout(timer); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || ('Pairing failed (HTTP ' + res.status + ').'));
    S.base = url; S.token = data.token || ''; S.online = true; S.tasksInit = false; S.pcTasks = null; S.pcCmdId = -1;
    LS.setItem('jarvis.base', S.base); LS.setItem('jarvis.token', S.token);
    closePair();
    ripple(1.2);
    await sayText('Linked to your computer, sir.');
    pollOnce();
  }catch(e){
    $('pErr').textContent = e.message || 'Pairing failed.';
  }finally{ $('pGo').disabled = false; }
}
$('pGo').onclick = pairNow;
$('pCancel').onclick = () => { closePair(); };
$('pCode').addEventListener('keydown', e => { if (e.key === 'Enter') pairNow(); });
$('pUrl').addEventListener('keydown', e => { if (e.key === 'Enter') $('pCode').focus(); });
$('pScan').onclick = async () => {
  if (!S.hello.canScan){ $('pErr').textContent = 'Scanning is not available on this device. Type the link instead.'; return; }
  const r = await ncall('scanQr', {}, 5000);
  if (!r.ok) $('pErr').textContent = r.error || 'Camera is not available.';
};
function onQr(text){
  text = String(text || '').trim();
  if (!S.pairOpen){ openPair(); }
  let url = text;
  let code = '';
  const m = text.match(/[?&#]pair=(\d{6})/);
  if (m) code = m[1];
  const um = text.match(/https?:\/\/[^\s]+/i);
  if (um) url = um[0].replace(/[?&#]pair=\d{6}$/, '');
  if (!/^https?:\/\//i.test(url)){ $('pErr').textContent = 'That QR code is not a JARVIS link.'; return; }
  $('pUrl').value = url.replace(/\/+$/, '');
  if (code) $('pCode').value = code;
  $('pErr').textContent = '';
  if (code){ pairNow(); } else { try { $('pCode').focus(); } catch(e){} }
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
    ['VOICE', hello.canSpeak ? 'neural speech online' : 'text only'],
    ['HEARING', hello.canListen ? 'always listening · wake word ready' : 'type to talk'],
    ['GESTURES', hello.canGestures ? 'camera hand tracking ready' : 'touch only'],
    ['AI LINK', (S.token && S.base) ? 'computer linked · ' + S.base.replace(/^https?:\/\//, '') : 'free AI standby · no key needed'],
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
  let greeting = 'All systems online, sir.';
  if (!hello.canListen) greeting += ' Speech input is not available, so tap the circle to type.';
  else if (S.token && S.base) greeting += ' Your computer link is ready. Say Jarvis for anything.';
  else greeting += ' Say Jarvis for anything. Say pair my PC to link your computer, or just ask me a question.';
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
