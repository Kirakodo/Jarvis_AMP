#!/bin/sh
# Baut das KI-Programm fürs Handy: llama-server aus llama.cpp (MIT), gleiche Version wie am PC (LL_VER in server/hud/assets/jarvis_cluster.py).
# Ergebnis: src/main/jniLibs/<abi>/libjarvis_ki.so. Der Name muss wie eine Bibliothek aussehen: Android packt nur solche Dateien aus,
# und nur von dort darf eine App ein Programm starten. Gestartet wird es von Ki.java.
#   arm64-v8a  libjarvis_ki.so      für Prozessoren ab 2018 (ARMv8.2 mit dotprod und fp16, z. B. Galaxy S10)
#              libjarvis_ki_alt.so  für ältere (z. B. Galaxy S6)
#              libjarvis_ki_neu.so  für neue ab etwa 2022 (dazu i8mm: liest Fragen deutlich schneller ein), nur in der Jarvis-App
#   x86_64     libjarvis_ki.so      für den Emulator-Test
# Aufruf: ki_bauen.sh arm64-v8a [x86_64]   (braucht ANDROID_NDK_HOME oder ANDROID_NDK_LATEST_HOME, cmake, make)
set -eu
VER=b13699
SHA=3bf940639501740fc1d3da1e288d0b9eb920705cf6cc6951f112fcc69aa6e7e6
HIER=$(cd "$(dirname "$0")" && pwd)
NDK=${ANDROID_NDK_HOME:-${ANDROID_NDK_LATEST_HOME:-}}
[ -n "$NDK" ] && [ -d "$NDK" ] || { echo "Android-NDK fehlt (ANDROID_NDK_HOME)" >&2; exit 1; }
BAU=${KI_BAU:-$HIER/build/ki}
mkdir -p "$BAU"
if [ ! -f "$BAU/src/CMakeLists.txt" ]; then
  curl -fsSL --retry 4 -o "$BAU/llama.tgz" "https://codeload.github.com/ggml-org/llama.cpp/tar.gz/refs/tags/$VER"
  echo "$SHA  $BAU/llama.tgz" | sha256sum -c -
  rm -rf "$BAU/src" && mkdir "$BAU/src" && tar xzf "$BAU/llama.tgz" -C "$BAU/src" --strip-components=1
fi

bau() {   # bau <abi> <name> <weitere cmake-Schalter>
  abi=$1; name=$2; shift 2
  cmake -S "$BAU/src" -B "$BAU/$abi-$name" -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" -DANDROID_ABI="$abi" -DANDROID_PLATFORM=android-28 \
    -DANDROID_STL=c++_static -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON \
    -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_APP=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_SUBPROCESS=OFF -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DGGML_CCACHE=OFF "$@"
  cmake --build "$BAU/$abi-$name" --target llama-server -j "$(nproc)"
  mkdir -p "$HIER/src/main/jniLibs/$abi"
  "$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip" -o "$HIER/src/main/jniLibs/$abi/lib$name.so" "$BAU/$abi-$name/bin/llama-server"
  ls -la "$HIER/src/main/jniLibs/$abi/lib$name.so"
}

for abi in "$@"; do
  case "$abi" in
    arm64-v8a)
      bau arm64-v8a jarvis_ki -DGGML_CPU_ARM_ARCH=armv8.2-a+dotprod+fp16
      bau arm64-v8a jarvis_ki_alt -DGGML_CPU_ARM_ARCH=armv8-a
      bau arm64-v8a jarvis_ki_neu -DGGML_CPU_ARM_ARCH=armv8.2-a+dotprod+fp16+i8mm ;;
    x86_64)   # der Emulator kennt nicht jede Erweiterung des Rechners, auf dem er läuft
      bau x86_64 jarvis_ki -DGGML_AVX=OFF -DGGML_AVX2=OFF -DGGML_BMI2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF ;;
    *) echo "Unbekannte Bauart: $abi" >&2; exit 1 ;;
  esac
done
