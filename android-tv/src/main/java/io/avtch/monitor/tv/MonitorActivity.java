package io.avtch.monitor.tv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.Toast;

public final class MonitorActivity extends Activity {
    private static final String HOST = "monitor.avtch.io";
    private static final String URL = "https://" + HOST + "/";
    private static final int BACKGROUND = Color.rgb(18, 18, 20);
    private static final long RETRY_MS = 15000;

    private FrameLayout root;
    private WebView browser;
    private Button retry;
    private final Runnable reconnect = this::loadDashboard;
    private final AutoStartReceiver wakeReceiver = new AutoStartReceiver();
    private boolean waitingForPermission;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        root = new FrameLayout(this);
        root.setBackgroundColor(BACKGROUND);
        setContentView(root);

        retry = new Button(this);
        retry.setAllCaps(false);
        retry.setText("Мониторинг недоступен. Нажмите ОК для повтора");
        retry.setOnClickListener(view -> loadDashboard());
        retry.setVisibility(View.GONE);
        root.addView(retry, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER));
        // Android delivers SCREEN_ON only to receivers registered at runtime.
        registerReceiver(wakeReceiver, new IntentFilter(Intent.ACTION_SCREEN_ON));
        loadDashboard();
        if (!Settings.canDrawOverlays(this) && !getPreferences(MODE_PRIVATE).getBoolean("askedAutoStart", false)) {
            showAutoStartSetup();
        }
    }

    private void showAutoStartSetup() {
        boolean enabled = Settings.canDrawOverlays(this);
        String message = enabled
                ? "Автозапуск включён. Чтобы отключить его, запретите Avatariya Monitor показ поверх других приложений."
                : "Чтобы мониторинг открывался при включении телевизора, разрешите Avatariya Monitor показ поверх других приложений. Затем нажмите «Назад».";
        new AlertDialog.Builder(this)
                .setTitle("Автозапуск мониторинга")
                .setMessage(message)
                .setPositiveButton("Открыть настройки", (dialog, which) -> openAutoStartSettings())
                .setNegativeButton(enabled ? "Закрыть" : "Позже", null)
                .setOnDismissListener(dialog -> {
                    getPreferences(MODE_PRIVATE).edit().putBoolean("askedAutoStart", true).apply();
                    if (browser != null) browser.requestFocus();
                })
                .show();
    }

    private void openAutoStartSettings() {
        Intent settings = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:" + getPackageName()));
        try {
            startActivity(settings);
            waitingForPermission = true;
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            Toast.makeText(this, "Откройте настройки ТВ → Приложения → Специальный доступ → Поверх других приложений", Toast.LENGTH_LONG).show();
        }
    }

    @Override
    public boolean onKeyUp(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_MENU) {
            showAutoStartSetup();
            return true;
        }
        return super.onKeyUp(keyCode, event);
    }

    private void loadDashboard() {
        root.removeCallbacks(reconnect);
        if (browser == null) {
            browser = new WebView(this);
            browser.setBackgroundColor(BACKGROUND);
            browser.setWebViewClient(new DashboardClient());
            WebSettings settings = browser.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setAllowFileAccess(false);
            settings.setAllowContentAccess(false);
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            settings.setUseWideViewPort(true);
            CookieManager.getInstance().setAcceptThirdPartyCookies(browser, false);
            root.addView(browser, 0);
        }
        retry.setVisibility(View.GONE);
        browser.setVisibility(View.VISIBLE);
        browser.requestFocus();
        browser.loadUrl(URL);
    }

    private void showRetry() {
        if (browser != null) browser.setVisibility(View.GONE);
        retry.setVisibility(View.VISIBLE);
        retry.requestFocus();
        root.removeCallbacks(reconnect);
        root.postDelayed(reconnect, RETRY_MS);
    }

    private void destroyBrowser() {
        if (browser == null) return;
        root.removeView(browser);
        browser.destroy();
        browser = null;
    }

    @Override
    protected void onResume() {
        super.onResume();
        // Keep the user-launched dashboard visible even if WebView pauses its media.
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (browser != null) browser.onResume();
        if (retry.getVisibility() == View.VISIBLE) loadDashboard();
        if (waitingForPermission) {
            waitingForPermission = false;
            String status = Settings.canDrawOverlays(this) ? "Автозапуск включён" : "Автозапуск выключен";
            Toast.makeText(this, status, Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    protected void onPause() {
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        root.removeCallbacks(reconnect);
        if (browser != null) browser.onPause();
        CookieManager.getInstance().flush();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        unregisterReceiver(wakeReceiver);
        root.removeCallbacks(reconnect);
        destroyBrowser();
        super.onDestroy();
    }

    private final class DashboardClient extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            return !"https".equalsIgnoreCase(url.getScheme()) || !HOST.equalsIgnoreCase(url.getHost())
                    || (url.getPort() != -1 && url.getPort() != 443);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame() && view == browser) showRetry();
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            if (request.isForMainFrame() && view == browser) showRetry();
        }

        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            if (view == browser) {
                destroyBrowser();
                showRetry();
            }
            return true;
        }
    }
}
