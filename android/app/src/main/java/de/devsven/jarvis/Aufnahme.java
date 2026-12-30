package de.devsven.jarvis;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/**
 * Kleiner eigener Datei-Anbieter für "Foto aufnehmen": Die Kamera-App schreibt das Foto hierhin
 * (Cache-Ordner "aufnahmen"), danach liest das HUD es wie eine gewählte Datei. Ohne AndroidX.
 */
public class Aufnahme extends ContentProvider {
    static final String AUTH = "de.devsven.jarvis.aufnahme";

    static Uri newPhoto(Context c) {
        File dir = new File(c.getCacheDir(), "aufnahmen");
        if (!dir.exists()) dir.mkdirs();
        File[] old = dir.listFiles();   // alte Aufnahmen (älter als 1 Tag) wegräumen
        if (old != null) for (File f : old) if (System.currentTimeMillis() - f.lastModified() > 86_400_000L) f.delete();
        String name = "foto-" + new java.text.SimpleDateFormat("yyyyMMdd-HHmmss", java.util.Locale.GERMANY).format(new java.util.Date()) + ".jpg";
        return Uri.parse("content://" + AUTH + "/" + name);
    }

    /** Text-Datei (z. B. exportierte Unterhaltung) zum Teilen ablegen, gibt die content://-Adresse zurück. */
    static Uri writeText(Context c, String name, String text) throws java.io.IOException {
        return writeBytes(c, name, text.getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }

    static Uri writeBytes(Context c, String name, byte[] daten) throws java.io.IOException {
        File dir = new File(c.getCacheDir(), "aufnahmen");
        if (!dir.exists()) dir.mkdirs();
        String n = name.replaceAll("[^\\w\\-. ]", "_");
        try (java.io.FileOutputStream o = new java.io.FileOutputStream(new File(dir, n))) {
            o.write(daten);
        }
        return Uri.parse("content://" + AUTH + "/" + Uri.encode(n));
    }

    private File file(Uri u) throws FileNotFoundException {
        String n = u.getLastPathSegment();
        if (n == null || n.contains("/") || n.contains("..")) throw new FileNotFoundException();
        return new File(new File(getContext().getCacheDir(), "aufnahmen"), n);
    }

    @Override public boolean onCreate() { return true; }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File f = file(uri);
        int m = mode.contains("w") ? ParcelFileDescriptor.MODE_WRITE_ONLY | ParcelFileDescriptor.MODE_CREATE | ParcelFileDescriptor.MODE_TRUNCATE
                : ParcelFileDescriptor.MODE_READ_ONLY;
        if (mode.contains("w")) { File d = f.getParentFile(); if (d != null && !d.exists()) d.mkdirs(); }
        return ParcelFileDescriptor.open(f, m);
    }

    @Override
    public Cursor query(Uri uri, String[] proj, String sel, String[] args, String sort) {
        File f;
        try { f = file(uri); } catch (FileNotFoundException e) { return null; }
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{f.getName(), f.length()});
        return c;
    }

    @Override public String getType(Uri uri) {
        String n = uri.getLastPathSegment();
        if (n != null && (n.endsWith(".txt") || n.endsWith(".md"))) return "text/plain";
        if (n != null && n.endsWith(".json")) return "application/json";
        if (n != null && n.endsWith(".pdf")) return "application/pdf";
        return "image/jpeg";
    }
    @Override public Uri insert(Uri uri, ContentValues v) { return null; }
    @Override public int delete(Uri uri, String s, String[] a) { return 0; }
    @Override public int update(Uri uri, ContentValues v, String s, String[] a) { return 0; }
}
