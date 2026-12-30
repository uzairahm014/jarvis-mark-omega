package com.jarvis.markomega;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.hardware.Camera;
import android.hardware.camera2.CameraManager;
import android.media.AudioManager;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.AlarmClock;
import android.provider.MediaStore;
import android.provider.Settings;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.view.SurfaceView;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.core.content.ContextCompat;

import com.journeyapps.barcodescanner.ScanOptions;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * The native side of the JS bridge inside the local hologram page.
 * Every command is real: Android speech recognition, Android TextToSpeech (British male voice
 * when the phone has one), haptics, torch, battery, volume, installed apps, calls, messages,
 * QR scanning and MediaPipe hand tracking.
 */
public class Bridge {
    private final Activity act;
    private final WebView web;
    private final SurfaceView preview;
    private final ActivityResultLauncher<ScanOptions> scanLauncher;
    private final Handler main = new Handler(Looper.getMainLooper());

    private TextToSpeech tts;
    private boolean ttsReady = false;
    private String currentUtt = null;
    private long currentSpeakId = -1;
    private long pendingSpeakId = -1;
    private String pendingSpeakText = null;
    private boolean speaking = false;

    private SpeechRecognizer sr;
    private final boolean sttAvailable;
    private boolean wantListen = false;
    private boolean listeningNow = false;
    private boolean listeningFailed = false;
    private int sttGen = 0;
    private long lastLevelAt = 0;

    private Runnable permOk = null;
    private Runnable permFail = null;
    private HandGestures hands;
    private boolean torchOn = false;

    public Bridge(Activity act, WebView web, SurfaceView preview, ActivityResultLauncher<ScanOptions> scanLauncher) {
        this.act = act;
        this.web = web;
        this.preview = preview;
        this.scanLauncher = scanLauncher;
        this.sttAvailable = SpeechRecognizer.isRecognitionAvailable(act);
        try {
            tts = new TextToSpeech(act, status -> main.post(() -> onTtsInit(status)));
        } catch (Throwable t) {
            tts = null;
        }
    }

    public void shutdown() {
        wantListen = false;
        stopStt();
        if (hands != null) {
            hands.stop();
            hands = null;
        }
        if (tts != null) {
            try {
                tts.stop();
                tts.shutdown();
            } catch (Throwable ignored) {
            }
            tts = null;
        }
        if (sr != null) {
            try {
                sr.destroy();
            } catch (Throwable ignored) {
            }
            sr = null;
        }
    }

    /* ---------------- JS -> native ---------------- */

    @JavascriptInterface
    public void post(String json) {
        try {
            final JSONObject m = new JSONObject(json);
            main.post(() -> handle(m));
        } catch (Throwable ignored) {
        }
    }

    /* ---------------- native -> JS ---------------- */

    private void emit(JSONObject o) {
        main.post(() -> {
            try {
                String s = o.toString();
                web.evaluateJavascript("window.jarvisNative&&window.jarvisNative(" + JSONObject.quote(s) + ")", null);
            } catch (Throwable ignored) {
            }
        });
    }

    private void reply(long id, boolean ok, JSONObject data, String error) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "reply");
            o.put("id", id);
            o.put("ok", ok);
            if (ok && data != null) o.put("data", data);
            if (!ok) o.put("error", error == null || error.isEmpty() ? "Failed." : error);
            emit(o);
        } catch (Throwable ignored) {
        }
    }

    private void emitEvent(String type, String key, Object value) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", type);
            if (key != null) o.put(key, value);
            emit(o);
        } catch (Throwable ignored) {
        }
    }

    /* ---------------- command router ---------------- */

    private void handle(JSONObject m) {
        String cmd = m.optString("cmd", "");
        long id = m.optLong("id", 0);
        try {
            switch (cmd) {
                case "hello": onHello(id); break;
                case "listen": onListen(id, m.optBoolean("on", false)); break;
                case "speak": onSpeak(id, m.optString("text", "")); break;
                case "stopSpeak": stopSpeaking(id); break;
                case "haptic": onHaptic(m.optString("kind", "soft")); reply(id, true, null, null); break;
                case "openUrl": onOpenUrl(id, m.optString("url", "")); break;
                case "openApp": openApp(id, m.optString("name", "")); break;
                case "dial": onDial(id, m.optString("number", "")); break;
                case "sms": onSms(id, m.optString("number", ""), m.optString("body", "")); break;
                case "shortcut": reply(id, false, null, "Shortcuts are only on iPhone, iPad and Mac, sir."); break;
                case "torch": onTorch(id, m.optBoolean("on", false)); break;
                case "battery": onBattery(id); break;
                case "volume": onVolume(id, m.optString("action", "up")); break;
                case "scanQr": onScanQr(id); break;
                case "gestures": onGestures(id, m.optBoolean("on", false)); break;
                case "http": work(id, () -> new JSONObject().put("body", PhoneTools.http(m.optString("url"), m.optInt("max", 300000)))); break;
                case "lanIp": work(id, () -> new JSONObject().put("ip", PhoneTools.lanAddress())); break;
                case "saveFile": work(id, () -> say(PhoneTools.save(act, m.optString("name"), m.optString("content")))); break;
                case "contact":
                    allowed(id, Manifest.permission.READ_CONTACTS, "I need access to your contacts for that, sir.",
                            () -> work(id, () -> PhoneTools.contact(act, m.optString("name"))));
                    break;
                case "remind":
                    notifying(id, () -> work(id, () -> say(PhoneTools.remind(act, m.optString("text"), m.optLong("seconds", 60)))));
                    break;
                case "ring":
                    if (LinkService.first(act, m.optLong("callId"))) PhoneTools.ring(act, m.optString("text"));
                    reply(id, true, null, null);
                    break;
                case "watch":
                    if (m.optString("base").isEmpty() || m.optLong("after", -1) < 0) LinkService.forgetRung(act);
                    if (m.optString("base").isEmpty()) {
                        LinkService.link(act, "", "", -1);
                        reply(id, true, null, null);
                    } else {
                        notifying(id, () -> {
                            LinkService.link(act, m.optString("base"), m.optString("token"), m.optLong("after", -1));
                            reply(id, true, null, null);
                        });
                    }
                    break;
                case "screenRead": screen(id, s -> s.read()); break;
                case "screenAct": screen(id, s -> s.act(m.optString("action"), m.optString("text"))); break;
                case "allowControl":
                    act.startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
                    reply(id, true, null, null);
                    break;
                default: reply(id, false, null, "Unknown command: " + cmd);
            }
        } catch (Throwable t) {
            reply(id, false, null, "Native error: " + t.getMessage());
        }
    }

    void announce(String text) {
        emitEvent("announce", "text", text);
    }

    private interface Job { JSONObject run() throws Exception; }
    private interface ScreenJob { String run(ControlService s) throws Exception; }

    private static JSONObject say(String message) throws Exception {
        return new JSONObject().put("message", message);
    }

    /** Runs slow work off the main thread and reports the result or the reason it failed. */
    private void work(long id, Job job) {
        new Thread(() -> {
            try {
                reply(id, true, job.run(), null);
            } catch (Throwable t) {
                reply(id, false, null, t.getMessage() == null ? "That did not work, sir." : t.getMessage());
            }
        }, "jarvis-tool").start();
    }

    private void screen(long id, ScreenJob job) {
        ControlService s = ControlService.active;
        if (s == null) {
            reply(id, false, null, "Phone control is off. Say: allow phone control.");
            return;
        }
        work(id, () -> say(job.run(s)));
    }

    private void allowed(long id, String permission, String why, Runnable go) {
        if (has(permission)) go.run();
        else requestPerms(new String[]{permission}, go, () -> reply(id, false, null, why));
    }

    private void notifying(long id, Runnable go) {
        if (Build.VERSION.SDK_INT < 33) go.run();
        else allowed(id, "android.permission.POST_NOTIFICATIONS", "I need permission for notifications to alert you, sir.", go);
    }

    private void onHello(long id) {
        try {
            JSONObject d = new JSONObject();
            String maker = Build.MANUFACTURER == null ? "" : Build.MANUFACTURER;
            String model = Build.MODEL == null ? "Android" : Build.MODEL;
            d.put("platform", "android");
            d.put("device", (maker + " " + model).trim());
            d.put("canListen", sttAvailable);
            d.put("canSpeak", tts != null);
            d.put("canScan", true);
            d.put("canGestures", true);
            d.put("canHttp", true);
            d.put("canRemind", true);
            d.put("canRing", true);
            d.put("canControl", ControlService.active != null);
            d.put("version", appVersion());
            reply(id, true, d, null);
        } catch (Throwable t) {
            reply(id, false, null, t.getMessage());
        }
    }

    private String appVersion() {
        try {
            return act.getPackageManager().getPackageInfo(act.getPackageName(), 0).versionName;
        } catch (Throwable t) {
            return "";
        }
    }

    /* ---------------- permissions ---------------- */

    private boolean has(String... perms) {
        for (String p : perms) {
            if (ContextCompat.checkSelfPermission(act, p) != PackageManager.PERMISSION_GRANTED) return false;
        }
        return true;
    }

    private void requestPerms(String[] perms, Runnable ok, Runnable fail) {
        permOk = ok;
        permFail = fail;
        act.requestPermissions(perms, 7001);
    }

    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        if (requestCode != 7001) return;
        boolean all = grantResults.length > 0;
        for (int r : grantResults) if (r != PackageManager.PERMISSION_GRANTED) all = false;
        Runnable ok = permOk, fail = permFail;
        permOk = null;
        permFail = null;
        if (all && ok != null) ok.run();
        else if (!all && fail != null) fail.run();
    }

    /* ---------------- speech recognition (STT) ---------------- */

    private void onListen(long id, boolean on) {
        if (!on) {
            wantListen = false;
            stopStt();
            reply(id, true, null, null);
            return;
        }
        if (!sttAvailable) {
            reply(id, false, null, "Speech recognition is not available on this phone. Enable the Google speech service, or tap the circle to type.");
            return;
        }
        if (!has(Manifest.permission.RECORD_AUDIO)) {
            requestPerms(new String[]{Manifest.permission.RECORD_AUDIO},
                    () -> startStt(id),
                    () -> reply(id, false, null, "Microphone permission is needed for voice commands, sir."));
            return;
        }
        startStt(id);
    }

    private void startStt(long id) {
        wantListen = true;
        listeningFailed = false;
        if (sr == null) {
            try {
                sr = SpeechRecognizer.createSpeechRecognizer(act);
                sr.setRecognitionListener(recognitionListener);
            } catch (Throwable t) {
                reply(id, false, null, "Speech recognition could not start: " + t.getMessage());
                return;
            }
        }
        reply(id, true, null, null);
        sttGen++;
        scheduleStt(120, sttGen);
    }

    private void scheduleStt(long delay, final int gen) {
        main.postDelayed(() -> {
            if (gen != sttGen || !wantListen || speaking || listeningNow || sr == null) return;
            try {
                Intent it = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                it.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                it.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US");
                it.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
                it.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
                it.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, false);
                sr.startListening(it);
                listeningNow = true;
            } catch (Throwable t) {
                listeningNow = false;
                scheduleStt(900, gen);
            }
        }, delay);
    }

    private void stopStt() {
        sttGen++;
        listeningNow = false;
        if (sr != null) {
            try {
                sr.cancel();
            } catch (Throwable ignored) {
            }
        }
    }

    private final RecognitionListener recognitionListener = new RecognitionListener() {
        @Override public void onReadyForSpeech(Bundle params) { }
        @Override public void onBeginningOfSpeech() { }
        @Override public void onRmsChanged(float rmsdB) {
            long now = SystemClock.elapsedRealtime();
            if (now - lastLevelAt < 70) return;
            lastLevelAt = now;
            float v = Math.max(0f, Math.min(1f, (rmsdB + 2f) / 12f));
            emitEvent("level", "v", v);
        }
        @Override public void onBufferReceived(byte[] buffer) { }
        @Override public void onEndOfSpeech() { }
        @Override public void onEvent(int eventType, Bundle params) { }

        @Override
        public void onPartialResults(Bundle partialResults) {
            String text = firstResult(partialResults);
            if (text != null && !text.isEmpty()) emitEvent("stt", "text", text);
        }

        @Override
        public void onResults(Bundle results) {
            listeningNow = false;
            String text = firstResult(results);
            if (text != null && !text.isEmpty()) {
                try {
                    JSONObject o = new JSONObject();
                    o.put("type", "stt");
                    o.put("text", text);
                    o.put("final", true);
                    emit(o);
                } catch (Throwable ignored) {
                }
            }
            scheduleStt(280, sttGen);
        }

        @Override
        public void onError(int error) {
            listeningNow = false;
            if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                wantListen = false;
                listeningFailed = true;
                emitEvent("listenError", "error", "Microphone permission is needed for voice commands.");
                return;
            }
            long delay = (error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY || error == SpeechRecognizer.ERROR_AUDIO) ? 1400 : 380;
            scheduleStt(delay, sttGen);
        }

        private String firstResult(Bundle b) {
            try {
                ArrayList<String> list = b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                if (list != null && !list.isEmpty()) return list.get(0);
            } catch (Throwable ignored) {
            }
            return null;
        }
    };

    /* ---------------- speech synthesis (TTS, British voice when available) ---------------- */

    private void onTtsInit(int status) {
        if (status != TextToSpeech.SUCCESS || tts == null) {
            ttsReady = false;
            if (pendingSpeakId >= 0) {
                long id = pendingSpeakId;
                pendingSpeakId = -1;
                pendingSpeakText = null;
                reply(id, false, null, "Text to speech is not ready on this phone. Install or enable a speech engine.");
            }
            return;
        }
        int lang = tts.setLanguage(Locale.UK);
        if (lang == TextToSpeech.LANG_MISSING_DATA || lang == TextToSpeech.LANG_NOT_SUPPORTED) {
            tts.setLanguage(Locale.US);
        }
        try {
            java.util.Set<Voice> voices = tts.getVoices();
            Voice best = null;
            int bestScore = -1;
            if (voices != null) {
                for (Voice v : voices) {
                    Locale l = v.getLocale();
                    if (l == null || !"en".equals(l.getLanguage())) continue;
                    String n = v.getName() == null ? "" : v.getName().toLowerCase(Locale.ROOT);
                    int score = 0;
                    if ("GB".equals(l.getCountry())) score += 5;
                    else if ("US".equals(l.getCountry())) score += 1;
                    if (n.contains("gbd") || n.contains("gbm") || n.contains("male")) score += 4;
                    if (n.contains("gbc") || n.contains("gbf") || n.contains("female")) score -= 2;
                    if (n.contains("network")) score += 1;
                    if (v.getQuality() >= Voice.QUALITY_HIGH) score += 2;
                    if (score > bestScore) {
                        bestScore = score;
                        best = v;
                    }
                }
            }
            if (best != null) tts.setVoice(best);
        } catch (Throwable ignored) {
        }
        tts.setPitch(0.9f);
        tts.setSpeechRate(0.96f);
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String utteranceId) { }
            @Override public void onDone(String utteranceId) { main.post(() -> finishSpeak(utteranceId, true, null)); }
            @Override public void onError(String utteranceId) { main.post(() -> finishSpeak(utteranceId, false, "The voice engine could not speak that.")); }
            @Override public void onStop(String utteranceId, boolean interrupted) { }
        });
        ttsReady = true;
        if (pendingSpeakId >= 0 && pendingSpeakText != null) {
            long id = pendingSpeakId;
            String text = pendingSpeakText;
            pendingSpeakId = -1;
            pendingSpeakText = null;
            speakNow(id, text);
        }
    }

    private void onSpeak(long id, String text) {
        text = text == null ? "" : text.trim();
        if (text.isEmpty()) {
            reply(id, true, null, null);
            return;
        }
        if (tts == null || !ttsReady) {
            pendingSpeakId = id;
            pendingSpeakText = text;
            return;   // onTtsInit answers when the engine is ready (or fails)
        }
        speakNow(id, text);
    }

    private void speakNow(long id, String text) {
        stopStt();                       // no listening while JARVIS talks
        stopSpeaking(-1);                // stop any previous sentence first
        speaking = true;
        currentSpeakId = id;
        currentUtt = "j" + id;
        emitEvent("speak", "on", true);
        int r = tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, currentUtt);
        if (r != TextToSpeech.SUCCESS) {
            finishSpeak(currentUtt, false, "The voice engine is busy.");
        }
    }

    private void finishSpeak(String utteranceId, boolean ok, String error) {
        if (utteranceId == null || currentUtt == null || !utteranceId.equals(currentUtt)) return;
        long id = currentSpeakId;
        currentUtt = null;
        currentSpeakId = -1;
        speaking = false;
        emitEvent("speak", "on", false);
        if (id >= 0) reply(id, ok, null, error);
        if (wantListen && !speaking) {
            sttGen++;
            scheduleStt(420, sttGen);
        }
    }

    private void stopSpeaking(long replyId) {
        boolean was = speaking;
        long id = currentSpeakId;
        currentUtt = null;
        currentSpeakId = -1;
        speaking = false;
        if (tts != null && ttsReady) {
            try {
                tts.stop();
            } catch (Throwable ignored) {
            }
        }
        if (was) emitEvent("speak", "on", false);
        if (id >= 0) reply(id, true, null, null);
        if (replyId >= 0) reply(replyId, true, null, null);
        if (wantListen && was) {
            sttGen++;
            scheduleStt(380, sttGen);
        }
    }

    /* ---------------- small native actions ---------------- */

    private void onHaptic(String kind) {
        try {
            Vibrator v = (Vibrator) act.getSystemService(Context.VIBRATOR_SERVICE);
            if (v == null || !v.hasVibrator()) return;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                if ("double".equals(kind)) {
                    v.vibrate(VibrationEffect.createWaveform(new long[]{0, 35, 50, 35}, -1));
                } else if ("success".equals(kind)) {
                    v.vibrate(VibrationEffect.createWaveform(new long[]{0, 22, 40, 22}, -1));
                } else {
                    v.vibrate(VibrationEffect.createOneShot(18, 160));
                }
            } else {
                v.vibrate("double".equals(kind) ? 110 : 20);
            }
        } catch (Throwable ignored) {
        }
    }

    private void onOpenUrl(long id, String url) {
        url = url == null ? "" : url.trim();
        if (url.isEmpty()) {
            reply(id, false, null, "No web address was given, sir.");
            return;
        }
        if (!url.matches("^[a-zA-Z][a-zA-Z0-9+.-]*:.*")) url = "https://" + url;
        try {
            Intent it = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            act.startActivity(it);
            reply(id, true, null, null);
        } catch (Throwable t) {
            reply(id, false, null, "I could not open that address, sir.");
        }
    }

    private Intent specialIntent(String q) {
        String s = q.replaceAll("^(the|my)\\s+", "");
        if (s.equals("settings") || s.equals("phone settings") || s.equals("system settings"))
            return new Intent(Settings.ACTION_SETTINGS);
        if (s.equals("wifi") || s.equals("wi-fi") || s.equals("wi fi")) return new Intent(Settings.ACTION_WIFI_SETTINGS);
        if (s.contains("bluetooth")) return new Intent(Settings.ACTION_BLUETOOTH_SETTINGS);
        if (s.contains("location") || s.contains("gps")) return new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS);
        if (s.contains("display") || s.contains("brightness")) return new Intent(Settings.ACTION_DISPLAY_SETTINGS);
        if (s.contains("sound") || s.contains("ringtone")) return new Intent(Settings.ACTION_SOUND_SETTINGS);
        if (s.equals("camera")) return new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA);
        if (s.equals("maps") || s.equals("google maps") || s.equals("map")) return new Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0"));
        if (s.equals("play store") || s.equals("google play") || s.equals("play store app") || s.equals("play"))
            return new Intent(Intent.ACTION_VIEW, Uri.parse("market://search?q=apps"));
        if (s.equals("messages") || s.equals("text messages") || s.equals("messaging") || s.equals("sms"))
            return new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_MESSAGING);
        if (s.equals("phone") || s.equals("dialer") || s.equals("dial pad") || s.equals("keypad"))
            return new Intent(Intent.ACTION_DIAL);
        if (s.equals("clock") || s.equals("alarm") || s.equals("alarms")) return new Intent(AlarmClock.ACTION_SHOW_ALARMS);
        if (s.equals("email") || s.equals("mail") || s.equals("gmail") || s.equals("e-mail"))
            return new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_EMAIL);
        if (s.equals("calendar")) return new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_CALENDAR);
        if (s.equals("browser") || s.equals("internet") || s.equals("web")) return new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.google.com"));
        return null;
    }

    private void openApp(long id, String name) {
        String raw = name == null ? "" : name.trim();
        String q = raw.toLowerCase(Locale.ROOT).replaceAll("^(the|my)\\s+", "");
        if (q.isEmpty()) {
            reply(id, false, null, "Name an app to open, sir.");
            return;
        }
        try {
            Intent it = specialIntent(q);
            String label = raw;
            if (it == null) {
                PackageManager pm = act.getPackageManager();
                Intent launcher = new Intent(Intent.ACTION_MAIN);
                launcher.addCategory(Intent.CATEGORY_LAUNCHER);
                List<ResolveInfo> apps = pm.queryIntentActivities(launcher, 0);
                int bestScore = 0;
                ResolveInfo best = null;
                String bestLabel = null;
                String compact = q.replace(" ", "");
                for (ResolveInfo ri : apps) {
                    String lb = String.valueOf(ri.loadLabel(pm)).toLowerCase(Locale.ROOT).trim();
                    String pkg = ri.activityInfo.packageName.toLowerCase(Locale.ROOT);
                    int score = 0;
                    if (lb.equals(q)) score = 100;
                    else if (lb.startsWith(q) || q.startsWith(lb)) score = 80;
                    else if (lb.contains(q)) score = 60;
                    else if (q.length() >= 3 && q.contains(lb)) score = 45;
                    else if (compact.length() >= 3 && pkg.contains(compact)) score = 35;
                    if (score > bestScore) {
                        bestScore = score;
                        best = ri;
                        bestLabel = String.valueOf(ri.loadLabel(pm));
                    }
                }
                if (best != null) {
                    it = new Intent(Intent.ACTION_MAIN);
                    it.addCategory(Intent.CATEGORY_LAUNCHER);
                    it.setClassName(best.activityInfo.packageName, best.activityInfo.name);
                    it.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
                    label = bestLabel;
                }
            } else {
                it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            }
            if (it == null) {
                reply(id, false, null, "I can't find an app called " + raw + " on your phone, sir.");
                return;
            }
            act.startActivity(it);
            JSONObject d = new JSONObject();
            d.put("message", "Opening " + label + ", sir.");
            reply(id, true, d, null);
        } catch (Throwable t) {
            reply(id, false, null, "I couldn't open " + raw + ", sir.");
        }
    }

    private void onDial(long id, String number) {
        final String num = number == null ? "" : number.replaceAll("[^0-9+]", "");
        if (num.replaceAll("\\D", "").length() < 3) {
            reply(id, false, null, "That phone number is too short, sir.");
            return;
        }
        if (has(Manifest.permission.CALL_PHONE)) {
            placeCall(id, num);
        } else {
            requestPerms(new String[]{Manifest.permission.CALL_PHONE},
                    () -> placeCall(id, num),
                    () -> openDialer(id, num, true));
        }
    }

    private void placeCall(long id, String num) {
        try {
            Intent it = new Intent(Intent.ACTION_CALL, Uri.fromParts("tel", num, null));
            it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            act.startActivity(it);
            JSONObject d = new JSONObject();
            d.put("message", "Calling now, sir.");
            reply(id, true, d, null);
        } catch (Throwable t) {
            openDialer(id, num, true);
        }
    }

    private void openDialer(long id, String num, boolean ok) {
        try {
            Intent it = new Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", num, null));
            it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            act.startActivity(it);
            JSONObject d = new JSONObject();
            d.put("message", "Opening the dialer, sir. Press call.");
            reply(id, true, d, null);
        } catch (Throwable t) {
            reply(id, false, null, "I could not open the dialer, sir.");
        }
    }

    private void onSms(long id, String number, String body) {
        final String num = number == null ? "" : number.replaceAll("[^0-9+]", "");
        if (num.replaceAll("\\D", "").length() < 3) {
            reply(id, false, null, "That phone number is too short, sir.");
            return;
        }
        try {
            Intent it = new Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", num, null));
            it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (body != null && !body.trim().isEmpty()) it.putExtra("sms_body", body.trim());
            act.startActivity(it);
            reply(id, true, null, null);
        } catch (Throwable t) {
            reply(id, false, null, "I could not open your messages app, sir.");
        }
    }

    private void onTorch(long id, boolean on) {
        if (on && !has(Manifest.permission.CAMERA)) {
            requestPerms(new String[]{Manifest.permission.CAMERA},
                    () -> setTorch(id, true),
                    () -> reply(id, false, null, "Camera permission is needed for the torch, sir."));
            return;
        }
        setTorch(id, on);
    }

    private void setTorch(long id, boolean on) {
        try {
            CameraManager cm = (CameraManager) act.getSystemService(Context.CAMERA_SERVICE);
            String camId = null;
            if (cm != null) {
                for (String c : cm.getCameraIdList()) {
                    android.hardware.camera2.CameraCharacteristics ch = cm.getCameraCharacteristics(c);
                    Boolean flash = ch.get(android.hardware.camera2.CameraCharacteristics.FLASH_INFO_AVAILABLE);
                    Integer face = ch.get(android.hardware.camera2.CameraCharacteristics.LENS_FACING);
                    if (flash != null && flash && (camId == null || (face != null && face == android.hardware.camera2.CameraCharacteristics.LENS_FACING_BACK))) {
                        camId = c;
                    }
                }
            }
            if (camId == null) {
                reply(id, false, null, "This phone has no torch, sir.");
                return;
            }
            cm.setTorchMode(camId, on);
            torchOn = on;
            reply(id, true, null, null);
        } catch (Throwable t) {
            reply(id, false, null, "I could not switch the torch, sir. " + t.getMessage());
        }
    }

    private void onBattery(long id) {
        try {
            Intent b = act.registerReceiver(null, new android.content.IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            int level = b != null ? b.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) : -1;
            int scale = b != null ? b.getIntExtra(BatteryManager.EXTRA_SCALE, 100) : 100;
            int status = b != null ? b.getIntExtra(BatteryManager.EXTRA_STATUS, -1) : -1;
            int plugged = b != null ? b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) : 0;
            int pct = (level >= 0 && scale > 0) ? Math.round(level * 100f / scale) : -1;
            if (pct < 0) {
                reply(id, false, null, "I could not read the battery, sir.");
                return;
            }
            boolean charging = status == BatteryManager.BATTERY_STATUS_CHARGING
                    || status == BatteryManager.BATTERY_STATUS_FULL || plugged != 0;
            JSONObject d = new JSONObject();
            d.put("level", pct);
            d.put("charging", charging);
            reply(id, true, d, null);
        } catch (Throwable t) {
            reply(id, false, null, "I could not read the battery, sir.");
        }
    }

    private void onVolume(long id, String action) {
        try {
            AudioManager am = (AudioManager) act.getSystemService(Context.AUDIO_SERVICE);
            if (am == null) {
                reply(id, false, null, "Audio control is not available, sir.");
                return;
            }
            String message;
            switch (action) {
                case "down":
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, 0);
                    message = "Volume down, sir.";
                    break;
                case "mute":
                    am.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0);
                    message = "Muted, sir.";
                    break;
                case "unmute": {
                    int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
                    am.setStreamVolume(AudioManager.STREAM_MUSIC, Math.max(1, max * 3 / 10), 0);
                    message = "Sound back on, sir.";
                    break;
                }
                default:
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, 0);
                    message = "Volume up, sir.";
            }
            JSONObject d = new JSONObject();
            d.put("message", message);
            reply(id, true, d, null);
        } catch (Throwable t) {
            reply(id, false, null, "I could not change the volume, sir.");
        }
    }

    private void onScanQr(long id) {
        if (has(Manifest.permission.CAMERA)) {
            launchScanner(id);
        } else {
            requestPerms(new String[]{Manifest.permission.CAMERA},
                    () -> launchScanner(id),
                    () -> reply(id, false, null, "Camera permission is needed to scan the QR code, sir."));
        }
    }

    private void launchScanner(long id) {
        try {
            ScanOptions options = new ScanOptions();
            options.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
            options.setPrompt("Scan the QR code in JARVIS on the PC");
            options.setBeepEnabled(false);
            options.setOrientationLocked(true);
            scanLauncher.launch(options);
            reply(id, true, null, null);
        } catch (Throwable t) {
            reply(id, false, null, "The scanner could not start, sir.");
        }
    }

    public void onQrResult(String text) {
        if (text != null && !text.trim().isEmpty()) emitEvent("qr", "text", text.trim());
    }

    private void onGestures(long id, boolean on) {
        if (!on) {
            if (hands != null) hands.stop();
            emitEvent("hand", "x", null);
            reply(id, true, null, null);
            return;
        }
        if (!has(Manifest.permission.CAMERA)) {
            requestPerms(new String[]{Manifest.permission.CAMERA},
                    () -> startGestures(id),
                    () -> reply(id, false, null, "Camera permission is needed for hand gestures, sir."));
            return;
        }
        startGestures(id);
    }

    private void startGestures(long id) {
        try {
            if (hands == null) {
                hands = new HandGestures(preview, this::onHandEvent);
            }
            boolean ok = hands.start();
            if (ok) {
                reply(id, true, null, null);
            } else {
                reply(id, false, null, "The hand tracker could not start on this phone, sir.");
            }
        } catch (Throwable t) {
            reply(id, false, null, "The hand tracker could not start, sir. " + t.getMessage());
        }
    }

    private void onHandEvent(JSONObject event) {
        emit(event);
    }
}
