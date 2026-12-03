# Troubleshooting

Start with `python -m pypdfcraft diagnose` - it shows the Python/CPU, which `pypdfcraft` was imported, where the
engine library was found and whether it loads.

| Symptom | Cause / fix |
|---|---|
| `ERROR: ...-android_24_arm64_v8a.whl is not a supported wheel on this platform` (Pydroid 3, Termux) | You downloaded the wrong Android wheel. `android_24_*` is only for CPython builds whose `sys.platform` is `android` (official Android CPython 3.13+, Chaquopy, BeeWare). **Pydroid 3 and Termux need the `linux_aarch64` wheel** (64-bit phone, `uname -m` = `aarch64`) or `linux_armv7l` (32-bit) from the GitHub Release. `pip debug --verbose` lists the tags your pip accepts. |
| `BadZipFile: Bad CRC-32` / `hash mismatch` while installing a wheel | The download is damaged (interrupted or re-packed). Download it again straight from the GitHub *Release* assets (not from inside an artifact zip), then check it: `python -c "import zipfile,sys;print(zipfile.ZipFile(sys.argv[1]).testzip())" file.whl` must print `None`. Compare with `SHA256SUMS.txt`. |
| `NativeLibraryError: Could not load the PdfCraft engine` | No wheel for your platform, or the library was moved. `pip install pypdfcraft` on a supported OS/CPU, or set `PDFCRAFT_LIB`. 32-bit Python on a 64-bit OS needs a 32-bit library. |
| `module 'pypdfcraft' has no attribute 'view'` (or `'load'`, `'preview'`) / `help()` lists only your own files | Python imported a **folder** called `pypdfcraft` that is not the package (e.g. the unzipped outer folder). Rename the outer folder or run from a different directory; `import pypdfcraft; print(pypdfcraft.__file__)` must end in `pypdfcraft/__init__.py`. |
| `OSError: ... failed to map segment` / `cannot open shared object file` on Android | Shared storage (`/sdcard`, `/storage/emulated/0`) is mounted `noexec`. pypdfcraft copies the library to private storage automatically; make sure `$HOME` (or `$PYPDFCRAFT_CACHE`) is writable. |
| `contract version mismatch` / `checksum mismatch` at import | The library does not belong to the installed bindings. Use the library from the same wheel, or regenerate `_bindings.py` (`scripts/gen_bindings.py`). |
| `OpenError: file not found` | Paths are made absolute from the *current directory*; check `os.getcwd()`. |
| `PasswordRequired` / `WrongPassword` | Pass `password="..."` (every function accepts it for the source file). |
| `compress()` result is the same size | The engine writes nothing when it cannot shrink a file; `r.written` is False and `out` is a copy of the input. Try `preset="mobile"` or other optimizer options. |
| `OcrModelsMissing` | `pip install "pypdfcraft[ocr]"` or `pypdfcraft.install_models()`. |
| `TextNotFound` | The text is not in the page's text layer (scanned page: run `ocr()`), or the phrase wraps across lines (`mode="paragraph"`). |
| Text edit refused for a character | The font cannot represent it and no standard font covers that script; use a different text or font. |
| `UserWarning: closed with unsaved changes` | You edited inside `with pdf.load(...)` without `doc.save(path)`; use `pdf.edit(...)` which saves for you. |
| Pydroid 3: `GUI applications cannot be ran from terminal` and then `preview() could not start the Tk GUI` | Pydroid only enables Tkinter when the script you run contains the line `import tkinter` (a library importing it is not enough). Put `import tkinter` at the top of your script and run it with the editor's yellow Run button, not from Pydroid's Terminal. |
| Pydroid 3: `No JNIEnv available in Terminal` / `NoSpeechEngine` from `read_aloud()` | Same cause as above: Android speech (`plyer`) needs Pydroid's GUI mode. Put `import tkinter` at the top of the script you run (and `pip install plyer`). |
| `preview()`: `needs Tkinter` / `needs Pillow` | Install them: `pip install pillow`; Linux `sudo apt install python3-tk`; Termux `pkg install python-tkinter`. |
| Windows: `ImportError`/DLL load failed | Install the 64-bit Python wheel matching your Python's CPU (`win_amd64` vs `win_arm64`). |
