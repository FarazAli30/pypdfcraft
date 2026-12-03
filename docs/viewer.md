# Seeing and reading a PDF

## `pdf.view()` - read the text in the console

```python
import pypdfcraft as pdf

pdf.view("report.pdf")               # prints every page's text
pdf.view("report.pdf", pages=[1, 2]) # only some pages (1-based; an int or a range works too)
```

Pages without a text layer (scans, pictures) are reported as such; run `pdf.ocr()` on the file to make them readable.
`pdf.extract_text()` returns the same text as a string instead of printing it.

## `pdf.preview()` - the real pages in a window

```python
pdf.preview("sample.pdf")                  # blocks until the window is closed
pdf.preview("sample.pdf", page=5)          # start on page 5
t = pdf.preview("sample.pdf", wait=False)  # returns a thread at once; the window runs in the background
t.join()                                   # (optional) wait for it; not available on macOS, where Tk needs the main thread
```

Tkinter runs behind the scenes - you never touch it. It needs **Tkinter** and **Pillow**
(`pip install pillow`; Linux: `sudo apt install python3-tk`; Termux: `pkg install python-tkinter`).

> **Pydroid 3:** add the line `import tkinter` at the top of the script you run. Pydroid only switches on its GUI support
> when it sees that import in the *main* script (an import inside a library is not enough), otherwise `Tk()` is an empty
> shell and `preview()` stops with an explanation:
>
> ```python
> import tkinter          # <- lets Pydroid 3 enable GUI mode
> import pypdfcraft as pdf
> pdf.preview("sample.pdf")
> ```

* **Scroll mode** (default): drag to pan (mouse wheel works too). Pages are rendered only when they come near the screen and
  a small cache is kept, so even huge files open instantly. The window re-fits the pages when it is resized or rotated.
* **Select Text mode** (press *Mode: Scroll*): drag across text to select it. Two blue handles appear - drag them to adjust;
  a **magnifier** (a real zoom of the page, with the highlight and a caret) floats above your finger while you drag.
* **Copy** puts the selected text on the clipboard: Android clipboard (via `plyer`) -> Tk clipboard -> `termux-clipboard-set`.
  If none is available the text is shown in a box so you can copy it by hand.

## Reading aloud in the window

The second toolbar is a player. It needs a speech engine (see [read-aloud](read-aloud.md)); the window shows only the PDF.

| Button | What it does |
|---|---|
| **Play** | starts at the first paragraph on screen; the same button then becomes **Pause** and **Resume** |
| **Prev / Next** | skip to the previous / next paragraph (also while playing) |
| **Stop** | ends reading and clears the highlight |
| **- / +** | slower / faster (restarts the current paragraph at the new speed) |

The paragraph being spoken is highlighted on the page in real time (and the exact word, with engines that report word
positions) and the page scrolls to follow it - drag or scroll yourself and it stops following until the next paragraph.
**Tap any paragraph while reading to jump there.** `pdf.preview("a.pdf", autoplay=True)` (or `pdf.read_aloud("a.pdf",
show=True)`) opens the window and starts reading at once. On a narrow phone screen the player wraps onto two rows.

## Building your own viewer

The engine renders pages to pixels; any toolkit can display them. These are the building blocks `preview()` uses:

```python
with pdf.load("a.pdf") as doc:
    img = doc.render(1, scale=1.5)                 # Image: .to_pil() / .to_numpy() / .save("p1.png")
    tile = doc.render(1, 4.0, region=(x, y, w, h)) # just a tile, in device pixels at that scale (zoom / magnifier)

    g = doc.nearest_glyph(1, x_pt, y_pt)           # glyph under a point (PDF points, top-left origin)
    doc.glyph_rect(1, g)                           # (x0, y0, x1, y1) of that glyph: where a selection handle sits
    doc.rects_between(1, g1, g2)                   # highlight rectangles of a selection, one per line
    doc.text_between(1, g1, g2)                    # the selected text (glyph indices inclusive, either order)
```

Divide canvas pixels by the render scale to get PDF points. Page numbers are 1-based everywhere on `Document`.
(The raw `doc.text_of(TextRange)` is lower level: its `TextRange` wants a **0-based** page and an **exclusive** `end`;
`text_between` hides that.)

* **Live edits:** after `doc.edit_line(...)` call `doc.render(...)` again - unsaved edits are rendered.
