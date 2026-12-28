package com.jarvis.markomega.remote;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.inputmethod.EditorInfo;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;

import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

/**
 * JARVIS Remote for Android: a full-screen native shell around the phone app served by the
 * user's own PC. First run: type the phone link shown in JARVIS (Settings -> Remote Access)
 * or scan its QR code. The link is saved; later starts go straight to the dashboard.
 */
public class MainActivity extends AppCompatActivity {
    private static final String PREFS = "jarvis";
    private static final String KEY_URL = "pc_url";

    private WebView web;
    private boolean webReady = false;
    private boolean onConnect = true;
    private SharedPreferences prefs;
    private EditText urlField;

    private final ActivityResultLauncher<ScanOptions> scanLauncher =
            registerForActivityResult(new ScanContract(), result -> {
                String value = result.getContents();
                if (value == null) {
                    return;
                }
                value = value.trim();
                if (value.startsWith("http://") || value.startsWith("https://")) {
                    openJarvis(value);
                } else {
                    Toast.makeText(this, "That QR code is not a JARVIS link.", Toast.LENGTH_SHORT).show();
                }
            });

    private final ActivityResultLauncher<String> cameraPermission =
            registerForActivityResult(new ActivityResultContracts.RequestPermission(), granted -> {
                if (granted) {
                    startScan();
                } else {
                    Toast.makeText(this, "Camera permission is needed to scan the QR code.", Toast.LENGTH_SHORT).show();
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        web = new WebView(this);
        String saved = prefs.getString(KEY_URL, "");
        if (saved == null || saved.isEmpty()) {
            showConnect("");
        } else {
            openJarvis(saved);
        }
    }

    private int dp(int value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private void showConnect(String prefill) {
        onConnect = true;
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(Color.parseColor("#03070C"));
        box.setGravity(Gravity.CENTER_VERTICAL);
        box.setPadding(dp(26), dp(26), dp(26), dp(26));

        TextView title = new TextView(this);
        title.setText("J.A.R.V.I.S.");
        title.setTextColor(Color.WHITE);
        title.setTextSize(30);
        title.setGravity(Gravity.CENTER);
        box.addView(title);

        TextView sub = new TextView(this);
        sub.setText("JARVIS REMOTE FOR ANDROID");
        sub.setTextColor(Color.parseColor("#00D4FF"));
        sub.setTextSize(11);
        sub.setGravity(Gravity.CENTER);
        sub.setPadding(0, dp(4), 0, dp(20));
        box.addView(sub);

        TextView hint = new TextView(this);
        hint.setText("On the PC open JARVIS, go to Settings \u2192 Remote Access and press START.\nScan the QR code, or type the phone link shown there.");
        hint.setTextColor(Color.parseColor("#8FA7BA"));
        hint.setTextSize(14);
        hint.setLineSpacing(0, 1.3f);
        hint.setPadding(0, 0, 0, dp(16));
        box.addView(hint);

        urlField = new EditText(this);
        urlField.setHint("http://192.168.1.20:8772");
        urlField.setText(prefill);
        urlField.setTextColor(Color.WHITE);
        urlField.setHintTextColor(Color.parseColor("#54748A"));
        urlField.setTextSize(16);
        urlField.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        urlField.setSingleLine(true);
        urlField.setImeOptions(EditorInfo.IME_ACTION_GO);
        urlField.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_GO) {
                connectFromField();
                return true;
            }
            return false;
        });
        box.addView(urlField);

        Button connect = new Button(this);
        connect.setText("CONNECT");
        connect.setOnClickListener(v -> connectFromField());
        box.addView(connect);

        Button scan = new Button(this);
        scan.setText("SCAN QR CODE");
        scan.setOnClickListener(v -> askCamera());
        box.addView(scan);

        setContentView(box);
    }

    private void connectFromField() {
        String value = urlField.getText().toString().trim();
        if (value.isEmpty()) {
            Toast.makeText(this, "Type the phone link shown in JARVIS on the PC.", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!value.startsWith("http://") && !value.startsWith("https://")) {
            value = "http://" + value;
        }
        openJarvis(value);
    }

    private void askCamera() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startScan();
        } else {
            cameraPermission.launch(Manifest.permission.CAMERA);
        }
    }

    private void startScan() {
        ScanOptions options = new ScanOptions();
        options.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
        options.setPrompt("Scan the QR code in JARVIS on the PC");
        options.setBeepEnabled(false);
        options.setOrientationLocked(true);
        scanLauncher.launch(options);
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void setupWeb() {
        if (webReady) {
            return;
        }
        webReady = true;
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        web.setBackgroundColor(Color.parseColor("#03070C"));
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    Toast.makeText(MainActivity.this,
                            "Cannot reach the PC. Check that JARVIS is running and the link is right.",
                            Toast.LENGTH_LONG).show();
                    showConnect(prefs.getString(KEY_URL, ""));
                }
            }
        });
    }

    private void openJarvis(String url) {
        onConnect = false;
        prefs.edit().putString(KEY_URL, url).apply();
        setupWeb();
        setContentView(web);
        web.loadUrl(url);
    }

    @Override
    public void onBackPressed() {
        if (!onConnect && web != null && web.canGoBack()) {
            web.goBack();
            return;
        }
        if (!onConnect) {
            showConnect(prefs.getString(KEY_URL, ""));
            return;
        }
        super.onBackPressed();
    }
}
