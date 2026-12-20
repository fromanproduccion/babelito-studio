#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT"

VERSION="${APP_VERSION:-1.3.1}"
ARCH="$(uname -m)"
if [ "$ARCH" = "arm64" ]; then
    ARCH_LABEL="arm64"
else
    ARCH_LABEL="x86_64"
fi

echo "==> Construyendo Babelito Studio v${VERSION} para macOS (${ARCH_LABEL})..."

rm -rf build dist pkg_root pkg_scripts dmg_root
mkdir -p pkg_root/Applications pkg_scripts dmg_root

pyinstaller --noconfirm --clean --windowed \
    --name "Babelito Studio" \
    --osx-bundle-identifier "com.fromanproduccion.babelitostudio" \
    --add-data "vlc_extension/babelito_studio.lua:vlc_extension" \
    --collect-all certifi \
    --collect-all faster_whisper \
    --collect-all ctranslate2 \
    --collect-all tokenizers \
    --collect-all huggingface_hub \
    --collect-all av \
    --collect-all deep_translator \
    babelito_studio/main.py

# Asegurar copia accesible del complemento VLC en Contents/Resources
mkdir -p "dist/Babelito Studio.app/Contents/Resources/vlc_extension"
cp "vlc_extension/babelito_studio.lua" "dist/Babelito Studio.app/Contents/Resources/vlc_extension/babelito_studio.lua"

# Firma ad-hoc (necesaria en Apple Silicon para evitar error de app dañada)
codesign --force --deep --sign - "dist/Babelito Studio.app"

# 1. Instalador nativo .pkg (incluye instalación automática del complemento VLC)
cp -R "dist/Babelito Studio.app" "pkg_root/Applications/Babelito Studio.app"
cp "$SCRIPT_DIR/postinstall" "pkg_scripts/postinstall"
chmod +x "pkg_scripts/postinstall"

COMPONENT_PKG="dist/BabelitoStudio-component.pkg"
FINAL_PKG="dist/BabelitoStudio-macOS-${ARCH_LABEL}.pkg"

pkgbuild \
    --root pkg_root \
    --scripts pkg_scripts \
    --identifier "com.fromanproduccion.babelitostudio" \
    --version "$VERSION" \
    --install-location "/" \
    "$COMPONENT_PKG"

productbuild --package "$COMPONENT_PKG" "$FINAL_PKG"
rm -f "$COMPONENT_PKG"

# 2. Imagen .dmg (arrastrar a Aplicaciones)
cp -R "dist/Babelito Studio.app" "dmg_root/Babelito Studio.app"
ln -s /Applications "dmg_root/Applications"

FINAL_DMG="dist/BabelitoStudio-macOS-${ARCH_LABEL}.dmg"
hdiutil create \
    -volname "Babelito Studio" \
    -srcfolder dmg_root \
    -ov \
    -format UDZO \
    "$FINAL_DMG"

rm -rf pkg_root pkg_scripts dmg_root

echo "==> Instaladores listos:"
ls -lh "$FINAL_PKG" "$FINAL_DMG"
