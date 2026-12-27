// Brücke zwischen der Helfer-App (Whisper.java) und whisper.cpp.
#include <jni.h>

#include <atomic>
#include <string>
#include <vector>

#include "ggml-backend.h"
#include "whisper.h"

namespace {
std::atomic<bool> g_stopp{false};

std::string text(JNIEnv *e, jstring s) {
    if (!s) return "";
    const char *c = e->GetStringUTFChars(s, nullptr);
    std::string r = c ? c : "";
    if (c) e->ReleaseStringUTFChars(s, c);
    return r;
}

void still(enum ggml_log_level, const char *, void *) {}
}  // namespace

extern "C" JNIEXPORT void JNICALL Java_de_devsven_jarvis_helfer_Whisper_start(JNIEnv *e, jclass, jstring ordner) {
    whisper_log_set(still, nullptr);
#ifdef HELFER_DL
    ggml_backend_load_all_from_path(text(e, ordner).c_str());
#else
    (void) e;
    (void) ordner;
#endif
}

extern "C" JNIEXPORT jlong JNICALL Java_de_devsven_jarvis_helfer_Whisper_laden(JNIEnv *e, jclass, jstring pfad) {
    if (ggml_backend_dev_count() == 0) return 0;
    whisper_context_params p = whisper_context_default_params();
    p.use_gpu = false;
    return reinterpret_cast<jlong>(whisper_init_from_file_with_params(text(e, pfad).c_str(), p));
}

extern "C" JNIEXPORT void JNICALL Java_de_devsven_jarvis_helfer_Whisper_frei0(JNIEnv *, jclass, jlong ctx) {
    whisper_free(reinterpret_cast<whisper_context *>(ctx));
}

extern "C" JNIEXPORT void JNICALL Java_de_devsven_jarvis_helfer_Whisper_stopp(JNIEnv *, jclass, jboolean an) {
    g_stopp = an;
}

// Rückgabe: UTF-8-Bytes (NewStringUTF versteht kein echtes UTF-8), null = abgebrochen oder Fehler
extern "C" JNIEXPORT jbyteArray JNICALL Java_de_devsven_jarvis_helfer_Whisper_text(JNIEnv *e, jclass, jlong ctx, jbyteArray pcm, jstring sprache,
                                                                                 jint threads, jboolean probe) {
    auto *w = reinterpret_cast<whisper_context *>(ctx);
    const jsize bytes = e->GetArrayLength(pcm);
    std::vector<int16_t> roh(bytes / 2);
    e->GetByteArrayRegion(pcm, 0, static_cast<jsize>(roh.size() * 2), reinterpret_cast<jbyte *>(roh.data()));
    std::vector<float> ton(roh.size());
    for (size_t i = 0; i < roh.size(); i++) ton[i] = static_cast<float>(roh[i]) / 32768.0f;

    std::string s = text(e, sprache);
    if (s.empty() || whisper_lang_id(s.c_str()) < 0) s = "auto";
    whisper_full_params p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    p.n_threads = threads;
    p.language = s.c_str();
    p.no_context = true;
    p.no_timestamps = false;
    p.suppress_nst = true;
    p.print_progress = p.print_realtime = p.print_timestamps = p.print_special = false;
    if (probe) {
        p.max_tokens = 32;
        p.temperature_inc = 0.0f;
    }
    p.abort_callback = [](void *) { return g_stopp.load(); };
    if (whisper_full(w, p, ton.data(), static_cast<int>(ton.size())) != 0 || g_stopp) return nullptr;
    std::string r;
    for (int i = 0; i < whisper_full_n_segments(w); i++) {
        if (whisper_full_get_segment_no_speech_prob(w, i) > 0.8f) continue;   // Stille: Whisper erfindet sonst Sätze
        r += whisper_full_get_segment_text(w, i);
    }
    jbyteArray a = e->NewByteArray(static_cast<jsize>(r.size()));
    if (a) e->SetByteArrayRegion(a, 0, static_cast<jsize>(r.size()), reinterpret_cast<const jbyte *>(r.data()));
    return a;
}
