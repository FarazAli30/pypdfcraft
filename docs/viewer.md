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

* **Scroll mode** (default): drag to pan (mouse wheel works too). Pages are rendered only when they come near the screen and
  a small cache is kept, so even huge files open instantly. The window re-fits the pages when it is resized or rotated.
* **Select Text mode** (press *Mode: Scroll*): drag across text to select it. Two blue handles appear - drag them to adjust;
  a **magnifier** (a real zoom of the page, with the highlight and a caret) floats above your finger while you drag.
* **Copy** puts the selected text on the clipboard: Android clipboard (via `plyer`) -> Tk clipboard -> `termux-clipboard-set`.
  If none is available the text is shown in a box so you can copy it by hand.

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
