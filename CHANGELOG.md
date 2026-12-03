# Changelog

All notable changes. Format: [Keep a Changelog](https://keepachangelog.com/); versions follow [SemVer](https://semver.org/).
The `Engine` line is the PdfCraft Rust engine version the wheels are built from.

## [0.5.0] - 2026-12-02
Engine: PdfCraft 0.18.1

### Added
* `pypdfcraft.view(src, pages=None)`: prints the text of a text-based PDF (and says so for scanned pages).
* `pypdfcraft.preview(src, page=1, wait=True)`: a real PDF preview window (Tkinter + Pillow, used behind the scenes) with lazy page
  rendering, touch-friendly text selection (adjustable handles), an Android-style **magnifier** while selecting, and a working
  **Copy** button (Android clipboard via plyer, Tk clipboard, termux-api, or a manual-copy box as the last resort).
  On Pydroid 3 the script that calls it needs a line `import tkinter` (Pydroid only enables GUI mode then); without it `preview()`
  stops with an explanation instead of a cryptic error.
* `Document.text_between(page, first, last)` and `Document.rects_between(...)`: selected text / highlight rectangles for a glyph
  range, with 1-based pages and inclusive glyph indices (the raw `TextRange` wants a 0-based page and an exclusive end).

* **Read-aloud player in `preview()`**: a second toolbar with Play / Pause / Resume, Prev / Next paragraph, Stop and speed. The
  paragraph being read is highlighted on the page in real time (the word too, where the engine reports it) and followed by
  scrolling; tap a paragraph to jump there. `preview(..., autoplay=True, rate=, backend=)` and `read_aloud(..., show=True)`.
* `android` speech engine (`pyjnius`, used first on Android): keeps one `TextToSpeech` alive so stop / pause / skip silence the
  voice immediately and the end of each paragraph is detected with `isSpeaking()`. plyer cannot stop speech and creates a new
  engine per sentence.

### Fixed
* `read_aloud()`: the `plyer` engine claimed to be available whenever `plyer` could be imported, then crashed with a bare
  `NotImplementedError` (plus a long plyer traceback) where Android cannot be reached - e.g. Pydroid 3's terminal mode (`No JNIEnv
  available in Terminal`). It now checks quietly whether it can really speak, falls through to the next engine, and otherwise raises
  `NoSpeechEngine` with instructions.

### Changed
* **`pypdfcraft.open()` was removed** (it was easily confused with Python's built-in `open`). Use `view()` to read, `preview()` to
  see, or `pypdfcraft.load()` for a `Document` object (`with pdf.load("a.pdf") as doc: ...`). Calling `pdf.open` now explains this.

## [0.4.0] - 2026-11-19
Engine: PdfCraft 0.18.1

### Added
* Full repository: Rust workspace (`rust/`), Python package (`src/pypdfcraft`), build scripts, tests, docs.
* GitHub Actions: CI, cross-platform wheel build (Linux glibc/musl x86_64+aarch64, macOS x86_64+arm64,
  Windows x64+ARM64, Android arm64-v8a/armeabi-v7a/x86_64/x86), release to PyPI + GitHub Releases, docs site.
* Optional output paths with automatic, never-overwriting names; `inplace=True`.
* `apply()` / `run_tool()` and the generated `pypdfcraft.<tool>()` one-shot functions: all 186 engine tools in one-call form.
* Curated functions for comments, links, bookmarks, attachments, signing, digital IDs, stamps, Fill & Sign, form fields,
  page boxes / insertion / replacement / numbering, Bates numbering, sanitising, backgrounds, initial view,
  accessibility, PDF/A verification, measuring, JavaScript, camera clean-up.
* Native text-geometry methods on `Document`: `glyph_count`, `nearest_glyph`, `glyph_rect`, `text_rects`.
* **Read Aloud**: `read_aloud()`, `to_audio()`, `reading_text()`, `voices()` and the `ReadAloud` controller (play / stop / pause / resume /
  forward / back, paragraph and word callbacks with page rectangles), using the engine's reading-order paragraphs and the
  system speech engine (espeak-ng, macOS `say`, Windows SAPI, pyttsx3, Termux, plyer); `python -m pypdfcraft read|voices`.
* `pypdfcraft-ocr-models` wheel (`pip install pypdfcraft[ocr]`); checksum-verified model download.
* `python -m pypdfcraft diagnose | tools | describe | run | catalog | stubs | install-models`.


### Changed
* Package renamed `pypdfcraft`; `src/` layout; the native library is found by `_loader` on all platforms
  (`_lib/` in the wheel, `PDFCRAFT_LIB`, private-storage copy on Android).
* Image conversion folders are named by format (`name_png/`, `name_jpg/`).

### Fixed
* New `scripts/verify_wheel.py`, run in CI after building, after downloading the artifacts and again right before the PyPI upload:
  zip CRCs, every file against RECORD, tag/metadata vs file name, and that the bundled library's format and CPU match the
  platform tag. A damaged or mislabelled wheel can no longer be published.
* Docs: Pydroid 3 / Termux need the `linux_aarch64` wheel, not `android_24_*`.
* Windows: the packaged licence text is verified ignoring line endings (a Windows checkout converts it to CRLF, which
  made the checksum fail and triggered a download).
* OCR-models wheel build: the CC-BY-SA licence text now ships inside the package (the creativecommons.org site answered
  `403 Forbidden` to CI runners) and downloads send a User-Agent.
* Packaging: removed the `License ::` classifiers that clash with the PEP 639 `license` expression (setuptools refused to build,
  so `pip install -e .` failed in CI); wheel `Requires-Dist` markers are now valid PEP 508 (`twine check` passes).
* CI: Linux jobs pinned to `ubuntu-24.04` (`ubuntu-latest` has no Python 3.9), `macos-latest`, `cargo ndk --platform 24`,
  portable smoke-test venv, grouped Dependabot updates; unit tests no longer assume `/` path separators.
* Engine `open` requires absolute paths: every path is made absolute and output folders are created.
* `Document.tool(name=...)` no longer clashes with a tool argument called `name`.
