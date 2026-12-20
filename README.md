# Babelito Studio 🎬🇪🇸

Aplicación de escritorio **100% gratuita y local** al estilo **MacWhisper** para generar subtítulos en español de cualquier video o audio (`MP4`, `MKV`, `MOV`, `AVI`, `WEBM`, `MP3`, `WAV`, `M4A`, etc.).

Sin suscripciones, sin API keys, sin necesidad de instalar Python ni `ffmpeg`.

---

## ✨ Características

- **Arrastrar y soltar** cualquier video o audio (igual que MacWhisper).
- **Transcripción local con Whisper (`faster-whisper`)**: `tiny`, `base`, `small` (recomendado), `medium` y `large-v3-turbo`.
- **Traducción automática al español** desde inglés, alemán, francés, italiano, portugués, chino, japonés, coreano, ruso y más (o detección automática).
- **Vista en tiempo real** con marcas de tiempo y **edición directa** de cualquier línea antes de exportar.
- **Búsqueda instantánea** en los subtítulos y modo opcional **bilingüe** (español + texto original).
- **Exportación en un clic** a **`.SRT`**, **`.VTT`**, **`.TXT`** (o guardado automático `<video>.es.srt` junto al archivo original).
- **Copiar texto** al portapapeles y **abrir carpeta** de salida.

---

## 📦 Instaladores (macOS y Windows)

Los instaladores se compilan automáticamente con **GitHub Actions** (`.github/workflows/build-installers.yml`):

- **macOS Apple Silicon (M1/M2/M3/M4):**
  - `BabelitoStudio-macOS-arm64.pkg` (instalador nativo)
  - `BabelitoStudio-macOS-arm64.dmg` (arrastrar a `Applications`)
- **macOS Intel:**
  - `BabelitoStudio-macOS-x86_64.pkg`
  - `BabelitoStudio-macOS-x86_64.dmg`
- **Windows 10/11:**
  - `BabelitoStudio-Setup.exe`
  - `BabelitoStudio-Windows-Portable.zip`

> **Nota para macOS:** si Gatekeeper muestra aviso de desarrollador no verificado la primera vez, hacé clic derecho en `Babelito Studio.app` → **Abrir**, o ejecutá en Terminal:
> ```bash
> xattr -cr "/Applications/Babelito Studio.app"
> ```

---

## 🛠️ Ejecutar desde código fuente (opcional)

```bash
python3 -m venv .venv
source .venv/bin/activate   # En Windows: .venv\Scripts\activate
pip install -e ".[dev]"
babelito-studio
```

### Compilar instalador en Mac localmente
```bash
chmod +x packaging/macos/*.sh packaging/macos/postinstall
./packaging/macos/build_macos.sh
```

## 🧪 Pruebas

```bash
pytest
```
