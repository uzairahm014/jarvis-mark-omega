package com.jarvis.markomega;

import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.SurfaceView;
import android.view.WindowManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

/**
 * JARVIS for Android. The interface, voice and gestures run on the phone itself:
 * the full-screen hologram page is bundled in assets/web, and this activity gives it a native
 * bridge for speech recognition, speech synthesis, haptics, torch, battery, apps, calls,
 * messages, QR scanning and camera hand tracking. A paired PC adds the big JARVIS brain.
 */
public class MainActivity extends AppCompatActivity {
    private WebView web;
    private SurfaceView preview;
    private Bridge bridge;
    private final ActivityResultLauncher<ScanOptions> scanLauncher =
            registerForActivityResult(new ScanContract(), result -> {
                if (bridge != null && result.getContents() != null) {
                    bridge.onQrResult(result.getContents());
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        WindowInsetsControllerCompat insets = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        insets.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        insets.hide(WindowInsetsCompat.Type.systemBars());
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().setStatusBarColor(Color.parseColor("#020A1A"));
        getWindow().setNavigationBarColor(Color.parseColor("#020A1A"));

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.parseColor("#020A1A"));

        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#020A1A"));
        root.addView(web, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        // A 2x2 pixel preview surface. The hand tracker reads camera frames but shows no preview:
        // the hologram is the only thing on screen.
        preview = new SurfaceView(this);
        root.addView(preview, new FrameLayout.LayoutParams(2, 2));

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(false);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if ("file".equals(uri.getScheme())) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (Exception ignored) {
                }
                return true;
            }
        });

        bridge = new Bridge(this, web, preview, scanLauncher);
        web.addJavascriptInterface(bridge, "JarvisNative");
        setContentView(root);
        web.loadUrl("file:///android_asset/index.html");
        setShowWhenLockedCompat();
        web.postDelayed(() -> sayFrom(getIntent()), 7500);      // after the loading screen

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                // No navigation UI: Back simply sends JARVIS to the background.
                moveTaskToBack(true);
            }
        });
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (bridge != null) bridge.onRequestPermissionsResult(requestCode, permissions, grantResults);
    }

    private void setShowWhenLockedCompat() {
        // Lets an answered call from JARVIS appear on the lock screen.
        if (android.os.Build.VERSION.SDK_INT >= 27) {
            setShowWhenLocked(getIntent() != null && getIntent().hasExtra("say"));
            setTurnScreenOn(true);
        }
    }

    /** Opened from a ringing call or a reminder: stop the ringing and say the message. */
    private void sayFrom(Intent intent) {
        String text = intent == null ? null : intent.getStringExtra("say");
        PhoneTools.stopRinging(this);
        if (text == null || bridge == null) return;
        intent.removeExtra("say");
        bridge.announce(text);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        sayFrom(intent);
    }

    @Override
    protected void onStart() {
        super.onStart();
        LinkService.appVisible = true;
    }

    @Override
    protected void onStop() {
        LinkService.appVisible = false;
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        if (bridge != null) bridge.shutdown();
        if (web != null) {
            web.removeJavascriptInterface("JarvisNative");
            web.destroy();
        }
        super.onDestroy();
    }
}
