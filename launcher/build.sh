#!/usr/bin/env bash
# 手工构建 Air-TV 桌面 APK（不依赖 Gradle）
# 需要：.sdk/android-6.0/android.jar、.sdk/android-14（build-tools 34）、JDK 8+
set -euo pipefail

cd "$(dirname "$0")"
SDK="${SDK:-../.sdk}"
BT="$SDK/android-14"
AJ="$SDK/android-6.0/android.jar"

[ -f "$AJ" ] || { echo "缺 android.jar：$AJ"; exit 1; }
[ -x "$BT/aapt2.exe" ] || { echo "缺 aapt2：$BT"; exit 1; }

rm -rf build dist
mkdir -p build/gen build/obj build/dex dist

echo "1/6 aapt2 compile"
"$BT/aapt2.exe" compile --dir res -o build/res.zip

echo "2/6 aapt2 link"
"$BT/aapt2.exe" link -o build/base.apk -I "$AJ" \
  --manifest AndroidManifest.xml -R build/res.zip \
  --java build/gen --auto-add-overlay \
  --min-sdk-version 23 --target-sdk-version 23

echo "3/6 javac"
javac -encoding UTF-8 -source 8 -target 8 -nowarn \
  -bootclasspath "$AJ" -d build/obj \
  $(find src build/gen -name "*.java")

echo "4/6 d8"
"$BT/d8.bat" --lib "$AJ" --min-api 23 --output build/dex \
  $(find build/obj -name "*.class")
python - <<'PY'
import zipfile
with zipfile.ZipFile("build/base.apk", "a", zipfile.ZIP_DEFLATED) as z:
    z.write("build/dex/classes.dex", "classes.dex")
PY

echo "5/6 zipalign"
"$BT/zipalign.exe" -f 4 build/base.apk build/aligned.apk

echo "6/6 sign"
if [ ! -f build/airtv.keystore ]; then
  keytool -genkeypair -keystore build/airtv.keystore -alias airtv \
    -storepass android -keypass android -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Air-TV, OU=Home, O=Air-TV, C=CN" >/dev/null 2>&1
fi
"$BT/apksigner.bat" sign --ks build/airtv.keystore --ks-pass pass:android \
  --key-pass pass:android --ks-key-alias airtv \
  --out dist/AirTV-Home.apk build/aligned.apk

ls -lh dist/AirTV-Home.apk
echo "✅ 构建完成：launcher/dist/AirTV-Home.apk"
