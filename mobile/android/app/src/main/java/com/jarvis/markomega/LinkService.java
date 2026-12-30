package com.jarvis.markomega;

import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** Asks the linked computer every few seconds whether JARVIS wants to ring, also while the app is closed. */
public class LinkService extends Service {
    static volatile boolean appVisible = false;     // the page itself polls while it is on screen
    private Thread worker;
    private volatile boolean stop = false;

    static void link(Context ctx, String base, String token, long after) {
        SharedPreferences p = prefs(ctx);
        p.edit().putString("base", base).putString("token", token).putLong("after", after).apply();
        Intent it = new Intent(ctx, LinkService.class);
        if (base.isEmpty() || token.isEmpty()) ctx.stopService(it);
        else ctx.startForegroundService(it);
    }

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences("link", MODE_PRIVATE);
    }

    /** True the first time a call id is seen, so the page and this service never ring twice. */
    static synchronized boolean first(Context ctx, long id) {
        if (id <= 0) return true;
        SharedPreferences p = prefs(ctx);
        if (id <= p.getLong("rung", 0)) return false;
        p.edit().putLong("rung", id).apply();
        return true;
    }

    /** A new link starts counting again, because the computer numbers its messages from one. */
    static void forgetRung(Context ctx) {
        prefs(ctx).edit().remove("rung").apply();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        PhoneTools.channels(this);
        if (Build.VERSION.SDK_INT >= 34) startForeground(40, PhoneTools.linkNote(this), ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING);
        else startForeground(40, PhoneTools.linkNote(this));
        if (worker == null) {
            worker = new Thread(this::loop, "jarvis-link");
            worker.start();
        }
        return START_STICKY;
    }

    private void loop() {
        while (!stop) {
            try {
                if (!appVisible) poll();
                Thread.sleep(8000);
            } catch (InterruptedException e) {
                return;
            } catch (Exception ignored) {
                // The computer is off or out of reach: try again on the next turn.
                try {
                    Thread.sleep(20000);
                } catch (InterruptedException e) {
                    return;
                }
            }
        }
    }

    private void poll() throws Exception {
        SharedPreferences p = prefs(this);
        String base = p.getString("base", ""), token = p.getString("token", "");
        if (base.isEmpty() || token.isEmpty()) return;
        HttpURLConnection c = (HttpURLConnection) new URL(base + "/api/phone/poll?after=" + p.getLong("after", -1)).openConnection();
        try {
            c.setConnectTimeout(5000);
            c.setReadTimeout(6000);
            c.setRequestProperty("Authorization", "Bearer " + token);
            if (c.getResponseCode() == 401) {
                stopSelf();
                return;
            }
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            try (InputStream in = c.getInputStream()) {
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            JSONObject body = new JSONObject(new String(out.toByteArray(), StandardCharsets.UTF_8));
            JSONArray list = body.optJSONArray("commands");
            for (int i = 0; list != null && i < list.length(); i++) {
                JSONObject item = list.getJSONObject(i);
                if (!"call".equals(item.optString("cmd")) || !first(this, item.optLong("id"))) continue;
                JSONObject args = item.optJSONObject("args");
                PhoneTools.ring(this, args == null ? "Your computer has finished, sir." : args.optString("text"));
            }
            p.edit().putLong("after", body.optLong("cursor", p.getLong("after", -1))).apply();
        } finally {
            c.disconnect();
        }
    }

    @Override
    public void onDestroy() {
        stop = true;
        if (worker != null) worker.interrupt();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
