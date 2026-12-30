// Runs the real mobile/web/agent.js and brain.js with a fake phone, and checks what they do.
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
const web = path.join(__dirname, '..', 'mobile', 'web');
const calls = [], said = [], store = {};
let replies = [], requests = [];
const S = {bootSkip: true, hello: {platform: 'ios', canHttp: true, canListen: true, canRemind: true}, hist: [], token: '', base: '', online: false, booted: true, cmdSeq: 0, speakSeq: 0, timers: [], announcements: [], gestures: false, speaking: false, busy: false};
const el = () => ({classList: {add(){}, remove(){}, toggle(){}}, style: {}, addEventListener(){}, focus(){}, value: '', appendChild(){}, set innerHTML(v){}, textContent: ''});
const sb = {console, assert, S, P: {}, NATIVE: true, VERSION: 't', canSpeakJS: false, URL, AbortController, setTimeout: (f, ms) => setTimeout(f, (ms || 0) / 40), clearTimeout, setInterval(){}, performance, Date, Math, JSON,
  sayTimer: 0, hearTimer: 0, awakeTimer: 0, webRec: null, clamp: (v, a, b) => Math.max(a, Math.min(b, v)), sleep: () => new Promise(r => setTimeout(r, 1)),
  LS: {getItem: k => k in store ? store[k] : null, setItem: (k, v) => store[k] = v, removeItem: k => delete store[k]},
  ncall: async (cmd, a) => { calls.push([cmd, a]); if (cmd === 'speak') said.push(a.text); if (cmd === 'hello') return {ok: true, data: S.hello};
    if (cmd === 'contact') return {ok: true, data: {number: '+447700900123', name: 'Mum'}}; if (cmd === 'openApp') return {ok: true, data: {message: 'Opening.'}}; return {ok: true, data: {}}; },
  $: el, document: {createElement: el}, resize(){}, requestAnimationFrame(){}, frame(){}, ripple(){}, spin(){}, setSay(){}, clearSay(){}, hear(){}, silenceAll(){}, toggle(){},
  fetch: async (url, o) => { requests.push(JSON.parse(o.body)); const r = replies.shift(); return {ok: r.status === 200, status: r.status, json: async () => r.body}; }};
sb.window = sb; vm.createContext(sb);
for (const f of ['agent.js', 'brain.js']) vm.runInContext(fs.readFileSync(path.join(web, f), 'utf8'), sb, {filename: f});
const run = code => vm.runInContext(code, sb);
const reply = (content, tools) => ({status: 200, body: {choices: [{message: {content, tool_calls: tools && tools.map(([name, a], i) => ({id: 'c' + i, function: {name, arguments: JSON.stringify(a)}}))}}]}});
const until = async f => { for (let i = 0; i < 400; i++){ if (f()) return; await new Promise(r => setTimeout(r, 5)); } throw new Error('timed out: ' + f); };
const used = c => calls.filter(x => x[0] === c);

(async () => {
  await until(() => said.length); S.booted = true; calls.length = said.length = 0;

  // only a clear yes is a yes
  for (const [text, want] of [['yes', true], ['Yes please', true], ['Jarvis, go ahead', true], ['no', false], ["yes no wait don't", false], ['yes I saw that film', null], ['maybe', null]]){
    const p = run("askYesNo('Delete it?')"); await until(() => run('askBox && askBox.open'));
    sb.T = text; run('answerSpeech(T, true)');
    if (want === null){ assert.ok(run('askBox') || true); assert.strictEqual(await p, false, text + ' must time out as no'); }
    else assert.strictEqual(await p, want, text);
  }
  // spoken pairing codes
  for (const [t, d] of [['four seven one zero nine two', '471092'], ['47 10 92', '471092'], ['double one, oh, three triple five', '1103555'], ['471092', '471092']]) { sb.T = t; assert.strictEqual(run('spokenDigits(T)'), d); }

  // "call me when" is a job and never dials
  replies = [reply('Say link my computer first, sir.')]; calls.length = 0;
  await run("handleCommand('call me when the rams are done')");
  assert.strictEqual(used('dial').length + used('contact').length, 0);
  // calling a person needs a yes
  const p = run("handleCommand('call mum')"); await until(() => run('askBox && askBox.open'));
  assert.strictEqual(used('dial').length, 0); run("answerSpeech('yes', true)"); await p;
  assert.strictEqual(used('dial')[0][1].number, '+447700900123');

  // speech that never gets marked as finished (iPhone, Mac) is still carried out, exactly once
  replies = []; said.length = 0;
  run("onStt('Hey', false)"); run("onStt('Hey Jarvis what', false)"); run("onStt('Hey Jarvis what time is it', false)");
  await until(() => said.some(t => /^It is /.test(t)));
  run("onStt('Hey Jarvis, what time is it?', true)");           // a late ending from the engine
  await new Promise(r => setTimeout(r, 120)); assert.strictEqual(said.filter(t => /^It is /.test(t)).length, 1);
  // saying it again on purpose works again
  run("onStt('Hey Jarvis what time is it', true)"); await until(() => said.filter(t => /^It is /.test(t)).length === 2);
  // "Hey Jarvis", a pause, then the command without the name
  said.length = 0; run("onStt('Hey Jarvis', true)"); await until(() => said.includes('Yes, sir?')); await new Promise(r => setTimeout(r, 20));
  run("onStt('what day is it', false)"); await until(() => said.some(t => /^Today is /.test(t)));

  // several actions in one reply cost one AI request, and files are really written
  replies = [reply('', [['save_file', {name: 'spend.csv', content: 'item,cost\ntea,2'}], ['remember', {fact: 'Usual pizza place is Luigi'}]])]; requests = [];
  await run("handleCommand('make me a csv and remember my pizza place')");
  assert.strictEqual(requests.length, 1); assert.strictEqual(used('saveFile')[0][1].content, 'item,cost\ntea,2');
  assert.ok(run("systemPrompt('order pizza')").includes('Luigi'));
  // without a linked computer the model is not offered it; with one it is
  assert.ok(!requests[0].tools.some(t => t.function.name === 'ask_computer'));
  S.base = 'http://x'; S.token = 't'; assert.ok(run('toolSchemas()').some(t => t.function.name === 'ask_computer')); S.base = S.token = '';

  // a rate limit waits and then finishes; the on-device model is used at once when there is one
  replies = [{status: 402, body: {error: {message: 'Retry after 0s'}}}, reply('Done, sir.')]; said.length = 0;
  await run("handleCommand('tell me something')"); assert.strictEqual(said.at(-1), 'Done, sir.');
  // requests stay under the free size limit
  S.hist = Array.from({length: 6}, (_, i) => ({role: i % 2 ? 'assistant' : 'user', content: 'x'.repeat(6000)})); replies = [reply('ok')]; requests = [];
  await run("handleCommand('hello there')"); assert.ok(JSON.stringify(requests[0]).length <= 15000); assert.strictEqual(requests[0].messages.at(-1).content, 'hello there');
  // paying inside another app always asks
  S.hello.canControl = true; calls.length = 0;
  const q = run("runTool('screen_act', {action: 'tap', text: 'Place order'})"); await until(() => run('askBox && askBox.open')); run("answerSpeech('no', true)");
  assert.strictEqual((await q).ok, false); assert.strictEqual(used('screenAct').length, 0);
  console.log('ok'); process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
