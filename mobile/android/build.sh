#!/usr/bin/env bash
# JDK 17 + Android SDK 35. Ejecutar después de npm ci --ignore-scripts en mobile/.
set -euo pipefail
shopt -s nullglob
umask 077
export TZ=UTC LC_ALL=C.UTF-8
: "${JAVA_HOME:?Define JAVA_HOME con la ruta de JDK 17.}"
: "${ANDROID_HOME:?Define ANDROID_HOME con la ruta del SDK de Android.}"
export PATH="$JAVA_HOME/bin:$PATH"
platform="$ANDROID_HOME/platforms/android-35"
tools="$ANDROID_HOME/build-tools/35.0.1"
module=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
root=$(cd "$module/../.." && pwd -P)
state="$root/data/android"
signing="$state/signing"
downloads="$root/mobile/downloads"
name=BoviScale-Campo.apk
universal=false
if [[ $# == 1 && $1 == --universal ]]; then
    universal=true
    downloads="$root/data/entrega/universal"
elif [[ $# != 0 ]]; then
    echo "Uso: bash android/build.sh [--universal]" >&2
    exit 2
fi

if [[ ! -f "$platform/android.jar" || ! -x "$tools/aapt2" || ! -x "$JAVA_HOME/bin/javac" ]] ||
   ! javac -version 2>&1 | grep -Eq '^javac 17([.]|$)'; then
    echo "Comprueba JDK 17, Android SDK Platform 35 y Build Tools 35.0.1." >&2
    exit 1
fi

mkdir -p "$state"
work=$(mktemp -d "$state/build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
trap 'exit 1' INT TERM HUP

cd "$root/mobile"
assets="$module/build/generated/campo"
mkdir -p "$assets/notices" "$assets/fonts"
python3 "$module/export_model.py" "$assets"
cp "$module"/notices/*.txt "$assets/notices/"
for pkg in react react-native react-native-vector-icons; do
    cp "node_modules/$pkg/LICENSE" "$assets/notices/$pkg-LICENSE.txt"
done
cp node_modules/react-native-vector-icons/Fonts/{Feather,MaterialCommunityIcons}.ttf "$assets/fonts/"
node bundle.cjs
# Generar bytecode con la misma versión de Hermes que el motor Android.
hermes="${HERMESC:-node_modules/react-native/sdks/hermesc/linux64-bin/hermesc}"
"$hermes" -O -emit-binary -out "$work/index.hbc" "$assets/index.android.bundle"
mv "$work/index.hbc" "$assets/index.android.bundle"
"${GRADLE_BIN:-$module/gradlew}" -p "$module" --console plain -PcampoUniversal="$universal" assembleRelease
apks=("$module"/build/outputs/apk/release/*-unsigned.apk)
[[ ${#apks[@]} == 1 ]] || { echo "Falta el APK de compilación." >&2; exit 1; }
cp "${apks[0]}" "$work/aligned.apk"
"$tools/zipalign" -c 4 "$work/aligned.apk"
"$tools/aapt2" dump permissions "$work/aligned.apk" > "$work/permissions"
for perm in INTERNET ACCESS_NETWORK_STATE RECEIVE_BOOT_COMPLETED; do
    grep -Fq "android.permission.$perm" "$work/permissions" || { echo "Falta $perm"; exit 1; }
done
if grep -Eq 'android.permission.(READ_EXTERNAL_STORAGE|WRITE_EXTERNAL_STORAGE|READ_MEDIA_IMAGES|MANAGE_EXTERNAL_STORAGE)' "$work/permissions"; then
    echo "Revisa los permisos del APK antes de distribuir." >&2
    exit 1
fi
for asset in index.android.bundle encoder.onnx regressor.bin fonts/Feather.ttf fonts/MaterialCommunityIcons.ttf; do
    unzip -tq "$work/aligned.apk" "assets/$asset" >/dev/null
done
python3 - "$work/aligned.apk" "$universal" <<'PY'
from sys import argv
from zipfile import ZipFile

expected = {"armeabi-v7a", "arm64-v8a"}
if argv[2] == "true":
    expected.update(("x86", "x86_64"))
with ZipFile(argv[1]) as apk:
    actual = {entry.split("/")[1] for entry in apk.namelist() if entry.startswith("lib/")}
    if expected != actual:
        raise SystemExit(f"Arquitecturas incorrectas en el APK: {sorted(actual)}")
PY

# Conservar ambos archivos para instalar futuras versiones encima de la anterior.
# El directorio data/ está excluido de Git. Nunca pasar la contraseña en los argumentos.
store="$signing/campo.p12"
password="$signing/campo.pass"
if [[ ! -e "$store" && ! -e "$password" ]]; then
    mkdir -m 700 "$work/signing"
    python3 -c 'import secrets; print(secrets.token_hex(32))' > "$work/signing/campo.pass"
    keytool -genkeypair -noprompt -alias campo -keyalg RSA -keysize 3072 -validity 10000 \
        -dname "CN=BoviScale Campo Pruebas" -storetype PKCS12 -keystore "$work/signing/campo.p12" \
        -storepass:file "$work/signing/campo.pass" -keypass:file "$work/signing/campo.pass"
    mv -T "$work/signing" "$signing"
fi
if [[ ! -s "$store" || ! -s "$password" || -L "$signing" || -L "$store" || -L "$password" ]]; then
    echo "Faltan archivos de firma válidos. Recupera la clave y la contraseña originales." >&2
    exit 1
fi
chmod 700 "$signing"
chmod 600 "$store" "$password"
"$tools/apksigner" sign --ks "$store" --ks-key-alias campo \
    --ks-pass "file:$password" \
    --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
    --v4-signing-enabled false --out "$work/$name" "$work/aligned.apk"
"$tools/apksigner" verify --verbose --print-certs "$work/$name"
"$tools/zipalign" -c 4 "$work/$name"
(cd "$work" && sha256sum "$name" > SHA256SUMS)
mkdir -p -m 755 "$downloads"
chmod 644 "$work/$name" "$work/SHA256SUMS"
mv -f "$work/$name" "$work/SHA256SUMS" "$downloads/"
(cd "$downloads" && sha256sum --check SHA256SUMS)
printf 'APK de pruebas verificado en %s/%s\n' "$downloads" "$name"
