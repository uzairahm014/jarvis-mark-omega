package com.jarvis.markomega;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.ContactsContract;
import android.provider.MediaStore;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.DateFormat;
import java.util.Collections;
import java.util.Date;

/** Device abilities the on-device agent uses: web reading, contacts, files, reminders and ringing. */
final class PhoneTools {
    static final String REMINDERS = "jarvis_reminders";
    static final String CALLS = "jarvis_calls";
    static final String LINK = "jarvis_link";

    private PhoneTools() { }

    /* ---------------- web ---------------- */

    /** Pages picked by the AI must be public: never the router, the computer or other home devices. */
    private static void requirePublic(URL url) throws Exception {
        String scheme = url.getProtocol();
        if (!"http".equals(scheme) && !"https".equals(scheme)) throw new Exception("That address is not a web page.");
        for (InetAddress a : InetAddress.getAllByName(url.getHost())) {
            byte[] b = a.getAddress();
            boolean uniqueLocal = b.length == 16 && (b[0] & 0xfe) == 0xfc;
            boolean carrier = b.length == 4 && (b[0] & 0xff) == 100 && (b[1] & 0xc0) == 64;
            if (a.isAnyLocalAddress() || a.isLoopbackAddress() || a.isLinkLocalAddress() || a.isSiteLocalAddress()
                    || a.isMulticastAddress() || uniqueLocal || carrier) throw new Exception("That address is not a public web page.");
        }
    }

    static String http(String address, int max) throws Exception {
        URL url = new URL(address);
        for (int hop = 0; hop < 6; hop++) {
            requirePublic(url);
            HttpURLConnection c = (HttpURLConnection) url.openConnection();
            try {
                c.setInstanceFollowRedirects(false);
                c.setConnectTimeout(12000);
                c.setReadTimeout(20000);
                c.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/124.0 Mobile Safari/537.36");
                int code = c.getResponseCode();
                String next = c.getHeaderField("Location");
                if (code >= 300 && code < 400 && next != null) {
                    url = new URL(url, next);
                    continue;
                }
                if (code >= 400) throw new Exception("The page answered with error " + code + ".");
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                byte[] buf = new byte[16384];
                int limit = Math.min(Math.max(max, 1000), 1000000), n;
                try (InputStream in = c.getInputStream()) {
                    while (out.size() < limit && (n = in.read(buf)) > 0) out.write(buf, 0, Math.min(n, limit - out.size()));
                }
                return new String(out.toByteArray(), StandardCharsets.UTF_8);
            } finally {
                c.disconnect();
            }
        }
        throw new Exception("That page redirects too many times.");
    }

    static String lanAddress() throws Exception {
        String other = null;
        for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
            if (!ni.isUp() || ni.isLoopback()) continue;
            for (InetAddress a : Collections.list(ni.getInetAddresses())) {
                if (!(a instanceof Inet4Address) || !a.isSiteLocalAddress()) continue;
                if (ni.getName().startsWith("wlan")) return a.getHostAddress();
                if (ni.getName().startsWith("eth") || ni.getName().startsWith("ap")) other = a.getHostAddress();
            }
        }
        if (other == null) throw new Exception("Connect to your home Wi-Fi first, sir.");
        return other;
    }

    /* ---------------- people, files ---------------- */

    static JSONObject contact(Context ctx, String name) throws Exception {
        Uri uri = Uri.withAppendedPath(ContactsContract.CommonDataKinds.Phone.CONTENT_FILTER_URI, Uri.encode(name));
        String[] want = {ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER,
                ContactsContract.CommonDataKinds.Phone.TYPE};
        JSONObject best = null;
        try (Cursor c = ctx.getContentResolver().query(uri, want, null, null, null)) {
            while (c != null && c.moveToNext()) {
                boolean mobile = c.getInt(2) == ContactsContract.CommonDataKinds.Phone.TYPE_MOBILE;
                if (best == null || mobile) best = new JSONObject().put("name", c.getString(0)).put("number", c.getString(1));
                if (mobile) break;
            }
        }
        if (best == null) throw new Exception("I cannot find " + name + " in your contacts, sir.");
        return best;
    }

    static String save(Context ctx, String name, String content) throws Exception {
        String clean = name.replaceAll("[\\\\/:?%*|\"<>\\p{Cntrl}]", "-").replaceAll("^[. ]+|[. ]+$", "");
        if (clean.isEmpty()) throw new Exception("That file name does not work, sir.");
        byte[] data = content.getBytes(StandardCharsets.UTF_8);
        if (Build.VERSION.SDK_INT >= 29) {              // Android renames duplicates itself
            ContentValues v = new ContentValues();
            v.put(MediaStore.Downloads.DISPLAY_NAME, clean);
            v.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/JARVIS");
            Uri uri = ctx.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            if (uri == null) throw new Exception("I could not create that file, sir.");
            try (OutputStream out = ctx.getContentResolver().openOutputStream(uri)) {
                if (out == null) throw new Exception("I could not write that file, sir.");
                out.write(data);
            }
            return "Saved " + clean + " in Downloads, JARVIS, sir.";
        }
        File dir = ctx.getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS);
        File file = new File(dir, clean);
        for (int n = 2; file.exists(); n++) file = new File(dir, n + "-" + clean);
        try (FileOutputStream out = new FileOutputStream(file)) {
            out.write(data);
        }
        return "Saved " + file.getName() + " in the JARVIS documents folder, sir.";
    }

    /* ---------------- reminders and ringing ---------------- */

    static void channels(Context ctx) {
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(REMINDERS, "Reminders", NotificationManager.IMPORTANCE_HIGH));
        nm.createNotificationChannel(new NotificationChannel(LINK, "Computer link", NotificationManager.IMPORTANCE_LOW));
        NotificationChannel calls = new NotificationChannel(CALLS, "Calls from JARVIS", NotificationManager.IMPORTANCE_HIGH);
        calls.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE), new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE).build());
        calls.setVibrationPattern(new long[]{0, 900, 700, 900, 700, 900});
        nm.createNotificationChannel(calls);
    }

    private static PendingIntent open(Context ctx, String say, int code) {
        Intent it = new Intent(ctx, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        if (say != null) it.putExtra("say", say);
        return PendingIntent.getActivity(ctx, code, it, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static Notification linkNote(Context ctx) {
        return new Notification.Builder(ctx, LINK).setSmallIcon(R.mipmap.ic_launcher).setContentTitle("J.A.R.V.I.S.")
                .setContentText("Watching your computer").setContentIntent(open(ctx, null, 1)).setOngoing(true).build();
    }

    /** Rings like a phone call. Answering opens JARVIS, which then speaks the message. */
    static void ring(Context ctx, String text) {
        channels(ctx);
        PendingIntent answer = open(ctx, text, 2);
        Notification n = new Notification.Builder(ctx, CALLS).setSmallIcon(R.mipmap.ic_launcher).setContentTitle("J.A.R.V.I.S. is calling")
                .setContentText(text).setCategory(Notification.CATEGORY_CALL).setContentIntent(answer).setFullScreenIntent(answer, true)
                .setAutoCancel(true).setTimeoutAfter(45000).build();
        n.flags |= Notification.FLAG_INSISTENT;         // keep ringing until it is answered or times out
        ctx.getSystemService(NotificationManager.class).notify(41, n);
    }

    static void stopRinging(Context ctx) {
        ctx.getSystemService(NotificationManager.class).cancel(41);
    }

    static String remind(Context ctx, String text, long seconds) {
        channels(ctx);
        long at = System.currentTimeMillis() + Math.max(1, seconds) * 1000;
        int code = (int) (at ^ text.hashCode());
        Intent it = new Intent(ctx, Alarm.class).putExtra("text", text).putExtra("code", code);
        PendingIntent pi = PendingIntent.getBroadcast(ctx, code, it, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        AlarmManager am = ctx.getSystemService(AlarmManager.class);
        if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
        else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
        return "I will remind you at " + DateFormat.getTimeInstance(DateFormat.SHORT).format(new Date(at)) + ", sir.";
    }

    public static final class Alarm extends BroadcastReceiver {
        @Override
        public void onReceive(Context ctx, Intent intent) {
            channels(ctx);
            String text = intent.getStringExtra("text");
            Notification n = new Notification.Builder(ctx, REMINDERS).setSmallIcon(R.mipmap.ic_launcher).setContentTitle("J.A.R.V.I.S.")
                    .setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setContentIntent(open(ctx, text, 3))
                    .setCategory(Notification.CATEGORY_REMINDER).setAutoCancel(true).build();
            ctx.getSystemService(NotificationManager.class).notify(intent.getIntExtra("code", 42), n);
        }
    }
}
