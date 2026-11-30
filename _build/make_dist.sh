#!/usr/bin/env bash
# Assemble the portable Windows package and its ZIP.
#
#   bash _build/make_dist.sh
#
# Expects the Flutter release build (build/windows/x64/runner/Release) and the
# PyInstaller engine build (_build/engine_dist/throw_seed_engine) to exist:
#
#   flutter build windows --release
#   python -m PyInstaller --noconfirm --clean --onedir --windowed \
#       --name throw_seed_engine --distpath _build/engine_dist \
#       --workpath _build/engine_build --specpath _build cv_module.py
set -euo pipefail
cd "$(dirname "$0")/.."

SP="$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
REL="build/windows/x64/runner/Release"
ENG="_build/engine_dist/throw_seed_engine"
DIST="_dist/Throw_a_Seed_Assistant"

rm -rf "$DIST"
mkdir -p "$DIST/engine" "$DIST/LICENSES"

# application
cp "$REL/throw_a_seed_assistant.exe" "$DIST/Throw a Seed Assistant.exe"
cp "$REL/flutter_windows.dll" "$DIST/"
cp -r "$REL/data" "$DIST/data"
# Microsoft VC++ runtime, so a machine without the redistributable still runs
for d in msvcp140.dll vcruntime140.dll vcruntime140_1.dll; do
  cp "/c/Windows/System32/$d" "$DIST/"
done

# engine + its templates (executable-relative, so the ZIP can be extracted anywhere)
cp -r "$ENG/." "$DIST/engine/"

# documents
cp _dist_src/README.txt "$DIST/"
cp _dist_src/LICENSES/THIRD_PARTY_NOTICES.txt "$DIST/LICENSES/"
cp "$SP/cv2/LICENSE.txt" "$DIST/LICENSES/opencv-LICENSE.txt"
cp "$SP/numpy-2.2.6.dist-info/LICENSE.txt" "$DIST/LICENSES/numpy-LICENSE.txt"
cp "$SP/mss-10.2.0.dist-info/licenses/LICENSE.txt" "$DIST/LICENSES/mss-LICENSE.txt"
cp "$SP/psutil-7.2.2.dist-info/LICENSE" "$DIST/LICENSES/psutil-LICENSE.txt"
cp "$SP/win32/License.txt" "$DIST/LICENSES/pywin32-License.txt"
cp "$(python -c 'import sys, os; print(os.path.join(sys.base_prefix, "LICENSE.txt"))')" \
   "$DIST/LICENSES/Python-LICENSE.txt"
cp "$SP/pyinstaller-6.22.3.dist-info/licenses/COPYING.txt" \
   "$DIST/LICENSES/PyInstaller-COPYING.txt"

rm -f Throw_a_Seed_Assistant_Portable.zip
powershell.exe -NoProfile -Command \
  "Compress-Archive -Path '_dist\\Throw_a_Seed_Assistant' -DestinationPath 'Throw_a_Seed_Assistant_Portable.zip' -CompressionLevel Optimal -Force"

echo "ok: $DIST"
echo "zip: $(du -h Throw_a_Seed_Assistant_Portable.zip | cut -f1)"
