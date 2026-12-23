package io.github.kristinbranson.timeflies;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageInfo;
import android.graphics.Color;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.ByteArrayInputStream;
import java.io.IOException;

/** Shows the clock's website, from copies of its files inside the application, on the whole screen. */
public class MainActivity extends Activity {
    /** Address given to the files in the application. Google keeps this name free for that, so it is no real website. */
    private static final String HOST = "appassets.androidplatform.net";
    private static final int BACKGROUND = Color.rgb(42, 47, 59);        // the same as in style.css
    private static final int MIN_CHROME = 99;                           // the oldest with all that main.js uses

    private WebView web;

    /** Keeps the screen on while the device is charging. On battery, it turns off as usual. */
    private final BroadcastReceiver power = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent battery) {
            boolean charging = battery.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0;
            getWindow().setFlags(charging ? WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON : 0, WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
    };

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().getDecorView().setBackgroundColor(BACKGROUND);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            // also use the parts of the screen beside a camera
            WindowManager.LayoutParams layout = getWindow().getAttributes();
            layout.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(layout);
        }
        if (chromeVersion() < MIN_CHROME) {
            new AlertDialog.Builder(this).setTitle("Time flies")
                .setMessage("The clock needs a newer version of Android System WebView. Update it in the Play Store, then start the clock again.")
                .setPositiveButton("Close", null).setOnDismissListener(dialog -> finish()).show();
            return;
        }
        web = new WebView(this);
        web.setBackgroundColor(BACKGROUND);
        web.setDefaultFocusHighlightEnabled(false);                     // Android would otherwise color the whole screen at the first touch
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);                            // remembers the time zone and offset
        settings.setMediaPlaybackRequiresUserGesture(false);
        web.setWebViewClient(new Client());
        setContentView(web);
        web.requestFocus();                                             // app.js hides the controls only while the page has the focus
        web.loadUrl("https://" + HOST + "/index.html");
    }

    /** Returns the version of Chrome that Android's web view is made from, or 0 if there is none. */
    private static int chromeVersion() {
        PackageInfo webView = WebView.getCurrentWebViewPackage();
        try {
            return webView == null ? 0 : Integer.parseInt(webView.versionName.split("\\.")[0]);
        } catch (NumberFormatException error) {
            return MIN_CHROME;                                          // a web view with other version numbers may work
        }
    }

    /** Gives the page its files, and opens links to elsewhere in the browser. */
    private class Client extends WebViewClient {
        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri address = request.getUrl();
            if (!HOST.equals(address.getHost())) return null;
            String file = address.getPath().substring(1);
            try {
                return new WebResourceResponse(contentType(file), null, getAssets().open(file));
            } catch (IOException error) {
                return new WebResourceResponse("text/plain", null, 404, "Not Found", null, new ByteArrayInputStream(new byte[0]));
            }
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            if (HOST.equals(request.getUrl().getHost())) return false;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, request.getUrl()));
            } catch (ActivityNotFoundException error) {
                // there is no browser, so the link does nothing
            }
            return true;
        }

        /** Starts again if Android stops the page, such as when memory runs out. Otherwise the application would close. */
        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            view.destroy(); web = null;
            recreate();
            return true;
        }
    }

    /** Returns the content type of a file, which scripts and videos do not work without. */
    private static String contentType(String file) {
        switch (file.substring(file.lastIndexOf('.') + 1)) {
            case "html": return "text/html";
            case "js": return "text/javascript";
            case "css": return "text/css";
            case "json": return "application/json";
            case "png": return "image/png";
            case "ttf": return "font/ttf";
            case "mp4": return "video/mp4";
            default: return "application/octet-stream";
        }
    }

    /** Hides Android's own bars. A swipe from the edge of the screen shows them for a moment. */
    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController bars = getWindow().getInsetsController();
            bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            bars.hide(WindowInsets.Type.systemBars());
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
    }

    @Override
    protected void onStart() {
        super.onStart();
        registerReceiver(power, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));       // also reports the present state at once
        if (web != null) web.onResume();
    }

    @Override
    protected void onStop() {
        if (web != null) web.onPause();
        unregisterReceiver(power);
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        if (web != null) web.destroy();
        super.onDestroy();
    }
}
