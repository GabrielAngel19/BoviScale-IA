#!/usr/bin/env bash
# Ejecutar después de build.sh. Solo el APK de prueba va en data/android.
# am instrument -w -r mx.boviscale.campo.test/.Smoke
set -euo pipefail
umask 077
export TZ=UTC LC_ALL=C
: "${JAVA_HOME:?Define JAVA_HOME para el JDK 17.}"
export PATH="$JAVA_HOME/bin:$PATH"
platform=${BOVI_PLATFORM:-${ANDROID_HOME:?Define ANDROID_HOME o BOVI_PLATFORM.}/platforms/android-35}
tools=${BOVI_TOOLS:-${ANDROID_HOME:?Define ANDROID_HOME o BOVI_TOOLS.}/build-tools/35.0.1}
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
state="$here/../../../data/android"
store="$state/signing/campo.p12"
password="$state/signing/campo.pass"
if [[ ! -s "$store" || ! -s "$password" || -L "$state/signing" || -L "$store" || -L "$password" ]]; then
    echo "Compila primero la aplicación para disponer de la firma local." >&2
    exit 1
fi
work=$(mktemp -d "$state/instrument.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
trap 'exit 1' INT TERM HUP
mkdir "$work"/{api,classes,dex}

# Compilar contra las firmas de la app. Las clases de producción y de ONNX
# proceden del APK de la app al ejecutar y se excluyen del DEX de pruebas.
if [[ -n "${ORT_AAR:-}" ]]; then
    cp -- "$ORT_AAR" "$work/ort.aar"
else
    curl --fail --location --silent --show-error --retry 2 --proto '=https' \
        https://repo.maven.apache.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/1.22.0/onnxruntime-android-1.22.0.aar \
        --output "$work/ort.aar"
fi
(cd "$work" && echo "04a4617a9c797cf49225595e45b5546081cb34c86ac817581141577d3b7dbfe2  ort.aar" | sha256sum --check -)
unzip -p "$work/ort.aar" classes.jar > "$work/ort.jar"
boot="$platform/android.jar:$tools/core-lambda-stubs.jar"
javac -encoding UTF-8 -source 8 -target 8 -proc:none -bootclasspath "$boot" \
    -classpath "$work/ort.jar" -d "$work/api" "$here"/../src/mx/boviscale/campo/{Trainer,FieldStore,Vision}.java
javac -encoding UTF-8 -source 8 -target 8 -proc:none -bootclasspath "$boot" \
    -classpath "$work/ort.jar:$work/api" -d "$work/classes" "$here/Smoke.java" "$here/TeamChecks.java"
"$tools/d8" --release --min-api 26 --lib "$platform/android.jar" \
    --classpath "$work/api" --classpath "$work/ort.jar" --output "$work/dex" \
    "$work"/classes/mx/boviscale/campo/test/*.class
"$tools/aapt2" link -o "$work/base.apk" -I "$platform/android.jar" --manifest "$here/AndroidManifest.xml"
python3 - "$work" <<'PY'
from pathlib import Path
import sys
from zipfile import ZipFile
work = Path(sys.argv[1])
with ZipFile(work / "base.apk", "a") as apk:
    apk.write(work / "dex/classes.dex", "classes.dex")
PY
"$tools/zipalign" 4 "$work/base.apk" "$work/aligned.apk"
"$tools/apksigner" sign --ks "$store" --ks-key-alias campo --ks-pass "file:$password" \
    --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
    --v4-signing-enabled false --out "$work/test.apk" "$work/aligned.apk"
"$tools/apksigner" verify --verbose "$work/test.apk"
"$tools/zipalign" -c 4 "$work/test.apk"
mv -f "$work/test.apk" "$state/android-test.apk"
echo "Prueba lista en data/android/android-test.apk"
echo "am instrument -w -r mx.boviscale.campo.test/.Smoke"
