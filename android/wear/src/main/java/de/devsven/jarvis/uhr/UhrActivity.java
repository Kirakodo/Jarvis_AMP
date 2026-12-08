package de.devsven.jarvis.uhr;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.speech.RecognizerIntent;
import android.speech.tts.TextToSpeech;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Locale;

/** Jarvis auf der Uhr: Kern antippen, sprechen, Antwort lesen (und hören). Die Frage geht übers Handy an den Server. */
public class UhrActivity extends Activity implements Uhr.Listener {
    private static final int REQ_SPEECH = 1;
    private final Handler h = new Handler(Looper.getMainLooper());
    private ImageView ring;
    private TextView status, question, answer, voiceBtn;
    private ScrollView scroll;
    private TextToSpeech tts;
    private boolean ttsReady, waiting;
    private final Runnable timeout = () -> {
        if (!waiting) return;
        waiting = false;
        show("Keine Antwort vom Handy. Bitte nochmal versuchen.", false);
    };

    protected boolean speakOnStart() { return false; }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        int side = (int) (getResources().getDisplayMetrics().widthPixels * 0.12f);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER_HORIZONTAL);
        col.setPadding(side, dp(22), side, dp(40));

        ring = new ImageView(this);
        ring.setImageResource(R.drawable.w_ring);
        ring.setContentDescription("Sprechen");
        ring.setOnClickListener(v -> listen());
        col.addView(ring, new LinearLayout.LayoutParams(dp(64), dp(64)));

        TextView title = text("JARVIS", 14, Uhr.TEXT);
        title.setTypeface(Typeface.create("sans-serif-condensed", Typeface.BOLD));
        title.setLetterSpacing(0.2f);
        col.addView(title);

        status = text("", 12, Uhr.MUTED);
        col.addView(status);

        TextView speak = button("🎤  Sprechen");
        speak.setOnClickListener(v -> listen());
        col.addView(speak, lp(dp(10)));

        question = text("", 13, Uhr.MUTED);
        question.setGravity(Gravity.START);
        col.addView(question, lp(dp(10)));

        answer = text("", 15, Uhr.TEXT);
        answer.setGravity(Gravity.START);
        col.addView(answer, lp(dp(4)));

        voiceBtn = button("");
        voiceBtn.setOnClickListener(v -> {
            boolean on = !Uhr.prefs(this).getBoolean("voice", true);
            Uhr.prefs(this).edit().putBoolean("voice", on).apply();
            if (!on && tts != null) tts.stop();
            voiceLabel();
        });
        col.addView(voiceBtn, lp(dp(14)));
        voiceLabel();

        scroll = new ScrollView(this);
        scroll.addView(col);
        setContentView(scroll);
        scroll.requestFocus(); // Drehkrone scrollt

        String last = Uhr.prefs(this).getString("answer", "");
        if (!last.isEmpty()) answer.setText(last);

        tts = new TextToSpeech(this, st -> {
            if (st == TextToSpeech.SUCCESS) { tts.setLanguage(Locale.GERMANY); ttsReady = true; }
        });
        if (b == null && speakOnStart()) h.postDelayed(this::listen, 150);
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (speakOnStart()) listen();
    }

    private TextView text(String s, float sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setGravity(Gravity.CENTER);
        return t;
    }

    private TextView button(String s) {
        TextView t = text(s, 14, Uhr.CYAN);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(0x2422D3EE);
        bg.setStroke(dp(1), 0x8C22D3EE);
        bg.setCornerRadius(dp(22));
        t.setBackground(bg);
        t.setPadding(dp(16), dp(9), dp(16), dp(9));
        return t;
    }

    private LinearLayout.LayoutParams lp(int top) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        p.topMargin = top;
        return p;
    }

    private void voiceLabel() {
        voiceBtn.setText(Uhr.prefs(this).getBoolean("voice", true) ? "🔊  Vorlesen an" : "🔇  Vorlesen aus");
    }

    private void paint(int st) {
        ring.setColorFilter(Uhr.color(st));
        status.setText(waiting ? "Jarvis denkt nach …" : Uhr.label(st));
    }

    @Override
    protected void onResume() {
        super.onResume();
        Uhr.listener = this;
        paint(Uhr.state(this));
        Uhr.ping(this, false);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (Uhr.listener == this) Uhr.listener = null;
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        h.removeCallbacksAndMessages(null);
        if (tts != null) tts.shutdown();
    }

    private void listen() {
        if (tts != null) tts.stop();
        Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "de-DE")
                .putExtra(RecognizerIntent.EXTRA_PROMPT, "Frag Jarvis …");
        try {
            startActivityForResult(i, REQ_SPEECH);
        } catch (ActivityNotFoundException e) {
            show("Diese Uhr hat keine Spracheingabe.", false);
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != REQ_SPEECH || res != RESULT_OK || data == null) return;
        ArrayList<String> r = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
        String said = r == null || r.isEmpty() ? "" : r.get(0).trim();
        if (said.isEmpty()) return;
        question.setText("„" + said + "“");
        answer.setText("");
        waiting = true;
        paint(Uhr.state(this));
        h.removeCallbacks(timeout);
        h.postDelayed(timeout, 100_000);
        Uhr.ask(this, said);
    }

    @Override
    public void answer(String show, String say, boolean ok) {
        if (!waiting && question.getText().length() == 0) { answer.setText(show); return; }
        waiting = false;
        h.removeCallbacks(timeout);
        show(show, ok);
        if (ok && ttsReady && Uhr.prefs(this).getBoolean("voice", true))
            tts.speak(say, TextToSpeech.QUEUE_FLUSH, null, "jarvis");
    }

    private void show(String text, boolean ok) {
        answer.setText(text);
        answer.setTextColor(ok ? Uhr.TEXT : Uhr.RED);
        paint(Uhr.state(this));
        scroll.post(() -> scroll.smoothScrollTo(0, question.getTop()));
        try {
            Vibrator v = getSystemService(Vibrator.class);
            if (v != null) v.vibrate(VibrationEffect.createOneShot(60, VibrationEffect.DEFAULT_AMPLITUDE));
        } catch (Exception ignored) {}
    }

    @Override
    public void status(int st) { paint(st); }
}
