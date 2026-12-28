package de.devsven.jarvis.helfer;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;

import com.google.android.gms.tasks.Tasks;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.latin.TextRecognizerOptions;

import java.io.IOException;
import java.util.concurrent.TimeUnit;

/** Texterkennung mit dem eingebauten Modell von ML Kit: rechnet nur auf dem Handy, kein Bild verlässt das Gerät. */
final class Ocr {
    private static final int MAX_SEITE = 4096;
    private TextRecognizer leser;

    synchronized String text(byte[] b) throws Exception {
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(b, 0, b.length, o);
        if (o.outWidth <= 0) throw new IOException("Bild nicht lesbar");
        int teiler = 1;
        while (Math.max(o.outWidth, o.outHeight) / teiler > MAX_SEITE) teiler *= 2;
        o = new BitmapFactory.Options();
        o.inSampleSize = teiler;
        Bitmap bild = BitmapFactory.decodeByteArray(b, 0, b.length, o);
        if (bild == null) throw new IOException("Bild nicht lesbar");
        try {
            if (leser == null) leser = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS);
            return Tasks.await(leser.process(InputImage.fromBitmap(bild, 0)), 100, TimeUnit.SECONDS).getText().trim();
        } finally {
            bild.recycle();
        }
    }

    synchronized void frei() {
        if (leser != null) leser.close();
        leser = null;
    }
}
