"""The window behind ``pypdfcraft.preview()``.

Tkinter and Pillow are imported only when a preview is opened, so ``import pypdfcraft`` stays
dependency-free.  Users never touch Tkinter: they call ``pypdfcraft.preview("a.pdf")``.

* Pages are rendered lazily (only the ones near the screen, small cache) - big PDFs open instantly.
* Mode button: *Scroll* (drag = pan) / *Select Text* (drag = select, blue handles to adjust, magnifier).
* Copy button: Android clipboard (plyer) -> Tk clipboard -> termux-api -> a dialog with selectable text.
"""
import os
import subprocess
import sys
import threading
import time
from bisect import bisect_right

from . import core
from .errors import PdfCraftError

MARGIN = 6            # px left/right of a page
GAP = 12              # px between pages
MAX_PAGE_W = 1200     # px; pages never get wider than this on big screens
MAX_CACHED = 8        # rendered pages kept in memory (others are dropped and re-rendered on demand)
ZOOM = 1.8            # magnifier zoom, relative to the page on screen
MAG_GAP = 34          # px between the selected line and the magnifier above it
HANDLE_DROP = 16      # px: handle circle centre below the bottom of its glyph
HANDLE_R = 10         # px: handle circle radius
HIT_R = 40            # px: touch tolerance around a handle
HIGHLIGHT = "#3399ff"
HANDLE = "#087cff"


def _is_android():
    return sys.platform == "android" or "ANDROID_ROOT" in os.environ or hasattr(sys, "getandroidapilevel")


def _gui():
    """Import the GUI toolkits, with a helpful message when they are missing."""
    try:
        import tkinter as tk
    except ImportError as e:
        raise PdfCraftError(
            "preview() needs Tkinter.  Linux: sudo apt install python3-tk   |   Termux: pkg install python-tkinter   |"
            "   Windows/macOS: use the python.org installer (it includes Tcl/Tk).") from e
    try:
        from PIL import Image, ImageDraw, ImageTk
    except ImportError as e:
        raise PdfCraftError('preview() needs Pillow: pip install pillow   (or pip install "pypdfcraft[pil]")') from e
    return tk, Image, ImageDraw, ImageTk


def preview(src, password=None, *, page=1, title=None, wait=True):
    """Implementation of :func:`pypdfcraft.preview`."""
    gui = _gui()                                   # fail early, in the caller's thread
    owns = not isinstance(src, core.Document)
    doc = core.load(src, password) if owns else src
    try:
        doc._p(page)                               # validates the start page (IndexError if out of range)
    except Exception:
        if owns:
            doc.close(discard_changes=True)
        raise
    name = os.path.basename(str(src)) if owns else (doc.info.name or "document")
    heading = title or f"{name} - pypdfcraft preview"

    def run():
        tk = gui[0]
        try:
            try:
                root = tk.Tk()
            except tk.TclError as e:
                raise PdfCraftError(f"preview() could not open a window ({e}). Is there a display?") from e
            _Viewer(root, doc, gui, heading, page)
            root.mainloop()
        finally:
            if owns:
                try:
                    doc.close(discard_changes=True)
                except Exception:                  # noqa: BLE001
                    pass

    if wait or sys.platform == "darwin":           # Tk must own the main thread on macOS
        run()
        return None
    t = threading.Thread(target=run, name="pypdfcraft-preview")
    t.start()
    return t


class _Page:
    __slots__ = ("num", "w", "h", "x0", "y0", "x1", "y1", "scale", "photo", "item", "failed")

    def __init__(self, num, w, h, x0, y0, x1, y1, scale):
        self.num, self.w, self.h = num, w, h
        self.x0, self.y0, self.x1, self.y1, self.scale = x0, y0, x1, y1, scale
        self.photo = self.item = None
        self.failed = False


class _Viewer:
    def __init__(self, root, doc, gui, title, start_page):
        self.root, self.doc = root, doc
        self.tk, self.PILImage, self.ImageDraw, self.ImageTk = gui
        tk = self.tk
        root.title(title)
        if not _is_android():
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            root.geometry(f"{min(MAX_PAGE_W + 40, sw - 80)}x{max(400, sh - 140)}+40+30")

        self.pages = []
        self._page_tops = []
        self.view_w = self.layout_w = 0
        self.select_mode = False
        self.sel_page = None
        self.anchor = self.focus = None        # glyph indices of the two selection ends
        self.dragging = None                   # None | "new" | "anchor" | "focus"
        self._grab = (0.0, 0.0)
        self.selected_text = ""
        self._mag = None                       # canvas item ids of the magnifier
        self._mag_photo = None
        self._mag_t = 0.0
        self._upd_job = self._cfg_job = self._mag_job = None

        # ---- toolbar
        bar = tk.Frame(root, bg="#1e1e1e")
        bar.pack(side="top", fill="x")
        self.mode_btn = tk.Button(bar, text="Mode: Scroll", bg="#333333", fg="white", relief="flat",
                                  padx=10, pady=8, command=self.toggle_mode)
        self.mode_btn.pack(side="left", padx=6, pady=4)
        self.page_var = tk.StringVar(value="")
        tk.Label(bar, textvariable=self.page_var, bg="#1e1e1e", fg="#cccccc").pack(side="left", padx=10)
        self.copy_btn = tk.Button(bar, text="Copy", bg="#1976d2", fg="white", relief="flat",
                                  padx=20, pady=8, command=self.copy_selection)
        self.copy_btn.pack(side="right", padx=6, pady=4)

        self.status_var = tk.StringVar(value="Scroll mode")
        tk.Label(root, textvariable=self.status_var, bg="#1e1e1e", fg="#a0d8ef", anchor="w",
                 padx=8, pady=5).pack(side="bottom", fill="x")

        # ---- canvas
        self.canvas = tk.Canvas(root, bg="#2b2b2b", highlightthickness=0, yscrollincrement=40)
        self.v_scroll = tk.Scrollbar(root, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_yscroll)
        self.v_scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<MouseWheel>", self._on_wheel)
        c.bind("<Button-4>", self._on_wheel)
        c.bind("<Button-5>", self._on_wheel)
        c.bind("<Configure>", self._on_configure)
        root.protocol("WM_DELETE_WINDOW", self.close)

        root.update()                          # map the window so the canvas has its real size
        self._layout()
        if start_page and start_page > 1 and self.pages:
            p = self.pages[min(start_page, len(self.pages)) - 1]
            c.yview_moveto(max(0.0, (p.y0 - GAP) / self.total_h))

    # ------------------------------------------------------------------ lifecycle
    def close(self):
        for job in (self._upd_job, self._cfg_job, self._mag_job):
            if job:
                try:
                    self.root.after_cancel(job)
                except Exception:              # noqa: BLE001
                    pass
        self.root.destroy()

    # ------------------------------------------------------------------ layout / lazy rendering
    def _layout(self):
        """(Re)compute where every page sits for the current window width.  Nothing is rendered here."""
        c = self.canvas
        keep = c.yview()[0] if self.pages else 0.0
        c.delete("all")
        self._mag = None
        self.sel_page, self.anchor, self.focus, self.dragging, self.selected_text = None, None, None, None, ""
        self.view_w = max(c.winfo_width(), 200)
        self.layout_w = c.winfo_width()
        pw = max(50, min(self.view_w - 2 * MARGIN, MAX_PAGE_W))
        x0 = (self.view_w - pw) // 2
        y = GAP
        self.pages = []
        for num, info in enumerate(self.doc.pages, 1):
            w_pt = float(info.width or 595.0)
            h_pt = float(info.height or 842.0)
            scale = pw / w_pt
            ph = max(1, int(round(h_pt * scale)))
            c.create_rectangle(x0, y, x0 + pw, y + ph, fill="white", outline="#555555", tags="placeholder")
            c.create_text(x0 + pw / 2, y + min(ph / 2, 80), text=f"Page {num}", fill="#999999", tags="placeholder")
            self.pages.append(_Page(num, w_pt, h_pt, x0, y, x0 + pw, y + ph, scale))
            y += ph + GAP
        self.total_h = y
        self._page_tops = [p.y0 for p in self.pages]
        c.configure(scrollregion=(0, 0, self.view_w, y))
        c.yview_moveto(keep)
        self._schedule_update()

    def _on_yscroll(self, first, last):
        self.v_scroll.set(first, last)
        self._schedule_update()

    def _schedule_update(self, delay=20):
        if self._upd_job is None:
            self._upd_job = self.root.after(delay, self._update_visible)

    def _page_index_at(self, cy):
        """Index of the page containing canvas y (or the nearest one)."""
        if not self.pages:
            return -1
        i = bisect_right(self._page_tops, cy) - 1
        return max(0, min(i, len(self.pages) - 1))

    def _page_at(self, cy):
        i = self._page_index_at(cy)
        if i < 0:
            return None
        p = self.pages[i]
        return p if p.y0 <= cy <= p.y1 else None

    def _update_visible(self):
        self._upd_job = None
        if not self.pages:
            return
        c = self.canvas
        h = max(c.winfo_height(), 1)
        top = c.canvasy(0)
        mid = top + h / 2
        self.page_var.set(f"Page {self._page_index_at(mid) + 1} / {len(self.pages)}")

        lo, hi = top - h, top + h + h                       # render one screen ahead on each side
        near = [p for p in self.pages if p.y1 >= lo and p.y0 <= hi]
        missing = sorted((p for p in near if p.photo is None and not p.failed),
                         key=lambda p: abs((p.y0 + p.y1) / 2 - mid))
        if missing:
            self._render_page(missing[0])
            if len(missing) > 1:                            # one page per tick keeps the UI responsive
                self._upd_job = self.root.after(5, self._update_visible)

        rendered = [p for p in self.pages if p.photo is not None]
        if len(rendered) > MAX_CACHED:
            far = sorted((p for p in rendered if p not in near and p is not self.sel_page),
                         key=lambda p: -abs((p.y0 + p.y1) / 2 - mid))
            for p in far[:len(rendered) - MAX_CACHED]:
                self.canvas.delete(p.item)
                p.photo = p.item = None

    def _render_page(self, p):
        c = self.canvas
        try:
            img = self.doc.render(p.num, p.scale).to_pil().convert("RGB")
            p.photo = self.ImageTk.PhotoImage(img, master=self.root)
            p.item = c.create_image(p.x0, p.y0, anchor="nw", image=p.photo, tags="pageimg")
            c.tag_lower(p.item)
            c.tag_lower("placeholder")                      # placeholders stay under everything
        except Exception as e:                              # noqa: BLE001
            p.failed = True
            c.create_text((p.x0 + p.x1) / 2, p.y0 + 40, fill="#cc4444", width=p.x1 - p.x0 - 20,
                          text=f"Could not draw page {p.num}: {e}")
        c.tag_raise("sel")
        c.tag_raise("magnifier")

    def _on_configure(self, event):
        if self._cfg_job:
            self.root.after_cancel(self._cfg_job)
        self._cfg_job = self.root.after(250, self._relayout_if_resized)

    def _relayout_if_resized(self):
        self._cfg_job = None
        if abs(self.canvas.winfo_width() - self.layout_w) > 4:
            self._layout()
            self.status_var.set("Select Text" if self.select_mode else "Scroll mode")

    def _on_wheel(self, event):
        if getattr(event, "num", None) == 4:
            step = -3
        elif getattr(event, "num", None) == 5:
            step = 3
        else:
            step = -3 if event.delta > 0 else 3
        self.canvas.yview_scroll(step, "units")

    # ------------------------------------------------------------------ mode
    def toggle_mode(self):
        self.select_mode = not self.select_mode
        self.dragging = None
        if self.select_mode:
            self.mode_btn.config(text="Mode: Select Text", bg="#0066cc")
            self.status_var.set("Drag across text to select. Move the blue handles to adjust.")
        else:
            self.mode_btn.config(text="Mode: Scroll", bg="#333333")
            self.clear_selection()
            self.status_var.set("Scroll mode")

    def clear_selection(self):
        self.canvas.delete("sel")
        self._hide_magnifier()
        self.sel_page = self.anchor = self.focus = self.dragging = None
        self.selected_text = ""

    # ------------------------------------------------------------------ geometry helpers
    def _to_pt(self, page, cx, cy):
        x = min(max((cx - page.x0) / page.scale, 0.0), page.w)
        y = min(max((cy - page.y0) / page.scale, 0.0), page.h)
        return x, y

    def _glyph_at(self, page, cx, cy):
        x, y = self._to_pt(page, cx, cy)
        try:
            return self.doc.nearest_glyph(page.num, x, y)
        except Exception:                                   # noqa: BLE001
            return None

    def _glyph_box(self, page, idx):
        x0, y0, x1, y1 = self.doc.glyph_rect(page.num, idx)
        s = page.scale
        return page.x0 + x0 * s, page.y0 + y0 * s, page.x0 + x1 * s, page.y0 + y1 * s

    def _handles(self):
        """``{"anchor": (x, y_bottom, glyph_height), "focus": ...}`` in canvas px, or None."""
        if self.sel_page is None or self.anchor is None or self.focus is None:
            return None
        ab = self._glyph_box(self.sel_page, self.anchor)
        fb = self._glyph_box(self.sel_page, self.focus)
        if self.anchor <= self.focus:                       # handles sit on the outer edges of the selection
            a_x, f_x = ab[0], fb[2]
        else:
            a_x, f_x = ab[2], fb[0]
        return {"anchor": (a_x, ab[3], ab[3] - ab[1]), "focus": (f_x, fb[3], fb[3] - fb[1])}

    def _hit_handle(self, cx, cy):
        hs = self._handles()
        if not hs:
            return None
        best, best_d = None, HIT_R ** 2
        for name, (x, yb, _gh) in hs.items():
            d = (cx - x) ** 2 + (cy - (yb + HANDLE_DROP)) ** 2
            if d <= best_d:
                best, best_d = name, d
        return best

    # ------------------------------------------------------------------ drawing the selection
    def redraw_selection(self):
        c = self.canvas
        c.delete("sel")
        if self.sel_page is None or self.anchor is None:
            return
        page, s = self.sel_page, self.sel_page.scale
        for x0, y0, x1, y1 in self.doc.rects_between(page.num, self.anchor, self.focus):
            c.create_rectangle(page.x0 + x0 * s, page.y0 + y0 * s, page.x0 + x1 * s, page.y0 + y1 * s,
                               fill=HIGHLIGHT, stipple="gray50", outline="", tags="sel")
        for x, yb, _gh in (self._handles() or {}).values():
            c.create_line(x, yb, x, yb + HANDLE_DROP - HANDLE_R + 2, fill=HANDLE, width=3, tags="sel")
            cy = yb + HANDLE_DROP
            c.create_oval(x - HANDLE_R, cy - HANDLE_R, x + HANDLE_R, cy + HANDLE_R,
                          fill=HANDLE, outline="white", width=2, tags="sel")
        c.tag_raise("sel")
        c.tag_raise("magnifier")

    # ------------------------------------------------------------------ magnifier (like Android's)
    def _mag_size(self):
        w = int(min(max(self.view_w * 0.36, 180), 340))
        return w, int(w * 0.42)

    def _hide_magnifier(self):
        if self._mag_job:
            try:
                self.root.after_cancel(self._mag_job)
            except Exception:                               # noqa: BLE001
                pass
            self._mag_job = None
        self.canvas.delete("magnifier")
        self._mag = self._mag_photo = None

    def _update_magnifier(self, force=False):
        """Show a zoomed view of the text under the dragged handle, floating above the finger."""
        if self.dragging is None or self.sel_page is None:
            return
        now = time.perf_counter()
        if not force and now - self._mag_t < 0.03:          # throttle; a trailing update keeps it exact
            if self._mag_job is None:
                self._mag_job = self.root.after(35, self._trailing_magnifier)
            return
        self._mag_t = now
        hs = self._handles()
        if not hs:
            return
        page = self.sel_page
        x, yb, gh = hs["anchor" if self.dragging == "anchor" else "focus"]
        s = page.scale
        S = s * ZOOM                                        # engine render scale of the magnified view
        mw, mh = self._mag_size()
        px, py = (x - page.x0) / s, (yb - gh / 2 - page.y0) / s            # point of interest, PDF points
        tx0, ty0 = int(round(px * S - mw / 2)), int(round(py * S - mh / 2))

        tile = self.PILImage.new("RGB", (mw, mh), (43, 43, 43))
        ix0, iy0 = max(tx0, 0), max(ty0, 0)
        ix1, iy1 = min(tx0 + mw, int(page.w * S)), min(ty0 + mh, int(page.h * S))
        if ix1 > ix0 and iy1 > iy0:
            try:
                im = self.doc.render(page.num, S, region=(ix0, iy0, ix1 - ix0, iy1 - iy0)).to_pil().convert("RGB")
                tile.paste(im, (ix0 - tx0, iy0 - ty0))
            except Exception:                               # noqa: BLE001
                pass
        overlay = self.PILImage.new("RGBA", (mw, mh), (0, 0, 0, 0))
        d = self.ImageDraw.Draw(overlay)
        for r in self.doc.rects_between(page.num, self.anchor, self.focus):
            d.rectangle([r[0] * S - tx0, r[1] * S - ty0, r[2] * S - tx0, r[3] * S - ty0], fill=(51, 153, 255, 90))
        d.line([(px * S - tx0, (yb - gh - page.y0) / s * S - ty0), (px * S - tx0, (yb - page.y0) / s * S - ty0)],
               fill=(8, 124, 255, 255), width=2)
        tile = self.PILImage.alpha_composite(tile.convert("RGBA"), overlay).convert("RGB")

        c = self.canvas
        left = c.canvasx(0)
        mx = min(max(x - mw / 2, left + 4), left + c.winfo_width() - mw - 4)
        my = yb - gh - mh - MAG_GAP
        if my < c.canvasy(0) + 4:                           # no room above: drop below the handle instead
            my = yb + HANDLE_DROP + HANDLE_R + 24
        self._mag_photo = self.ImageTk.PhotoImage(tile, master=self.root)
        if self._mag is None:
            shadow = c.create_rectangle(0, 0, 1, 1, fill="black", stipple="gray25", outline="", tags="magnifier")
            image = c.create_image(0, 0, anchor="nw", tags="magnifier")
            border = c.create_rectangle(0, 0, 1, 1, outline="#8a8f98", width=2, tags="magnifier")
            self._mag = (shadow, image, border)
        shadow, image, border = self._mag
        c.coords(shadow, mx + 3, my + 3, mx + mw + 3, my + mh + 3)
        c.coords(image, mx, my)
        c.itemconfigure(image, image=self._mag_photo)
        c.coords(border, mx, my, mx + mw, my + mh)
        c.tag_raise("magnifier")

    def _trailing_magnifier(self):
        self._mag_job = None
        self._update_magnifier(force=True)

    # ------------------------------------------------------------------ touch / mouse
    def on_press(self, event):
        if not self.select_mode:
            self.canvas.scan_mark(event.x, event.y)
            return
        cx, cy = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        self.dragging = None

        hit = self._hit_handle(cx, cy)                      # 1. grab an existing handle
        if hit:
            self.dragging = hit
            x, yb, _gh = self._handles()[hit]
            self._grab = (cx - x, cy - (yb + HANDLE_DROP))  # keep the finger's offset from the handle centre
            self._update_magnifier(force=True)
            return

        page = self._page_at(cy)
        if page is None:
            return
        idx = self._glyph_at(page, cx, cy)
        if idx is None:
            self.status_var.set("No selectable text here (scanned page? run ocr() first)")
            return
        if self.sel_page is page and self.anchor is not None:   # 2. touching the selection keeps it
            lo, hi = sorted((self.anchor, self.focus))
            if lo <= idx <= hi:
                return

        self.clear_selection()                              # 3. start a new selection
        self.sel_page, self.anchor, self.focus = page, idx, idx
        self.dragging, self._grab = "new", (0.0, 0.0)
        self.redraw_selection()
        self._update_magnifier(force=True)

    def on_drag(self, event):
        if not self.select_mode:
            self.canvas.scan_dragto(event.x, event.y, gain=1)
            return
        if self.dragging is None or self.sel_page is None:
            return
        cx, cy = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        if self.dragging == "new":
            px, py = cx, cy
        else:                                               # map the handle position back onto its text line
            _x, _yb, gh = self._handles()[self.dragging]
            px, py = cx - self._grab[0], cy - self._grab[1] - HANDLE_DROP - gh / 2
        idx = self._glyph_at(self.sel_page, px, py)
        if idx is None:
            return
        cur = self.anchor if self.dragging == "anchor" else self.focus
        if idx == cur:
            return
        if self.dragging == "anchor":
            self.anchor = idx
        else:
            self.focus = idx
        self.redraw_selection()
        self._update_magnifier()

    def on_release(self, event):
        if not self.select_mode or self.dragging is None:
            return
        self.dragging = None
        self._hide_magnifier()
        self.selected_text = self._extract()
        if self.selected_text.strip():
            self.status_var.set(f"Selected: {len(self.selected_text)} characters")
        else:
            self.status_var.set("No selectable text found")
        self.redraw_selection()

    # ------------------------------------------------------------------ copy
    def _extract(self):
        if self.sel_page is None or self.anchor is None or self.focus is None:
            return ""
        try:
            return self.doc.text_between(self.sel_page.num, self.anchor, self.focus)
        except Exception as e:                              # noqa: BLE001
            self.status_var.set(f"Could not read the selection: {e}")
            return ""

    def _to_clipboard(self, text):
        """Try every clipboard we know; return the name of the one that worked (or None)."""
        try:                                                # Android (Pydroid / Chaquopy ...) through plyer
            from plyer import clipboard
            clipboard.copy(text)
            return "plyer"
        except Exception:                                   # noqa: BLE001
            pass
        try:                                                # Tk's own clipboard (desktop; some Android builds)
            r = self.root
            r.clipboard_clear()
            r.clipboard_append(text)
            r.update()
            try:
                if r.clipboard_get() != text:
                    raise ValueError("clipboard did not take the text")
            except self.tk.TclError:
                pass                                        # cannot read it back - assume the append worked
            return "tk"
        except Exception:                                   # noqa: BLE001
            pass
        try:                                                # Termux with the Termux:API app
            subprocess.run(["termux-clipboard-set"], input=text.encode("utf-8"), check=True, timeout=5)
            return "termux"
        except Exception:                                   # noqa: BLE001
            return None

    def _show_text_dialog(self, text):
        """Last resort when no clipboard works: show the text so it can be selected by hand."""
        tk = self.tk
        win = tk.Toplevel(self.root)
        win.title("Selected text")
        box = tk.Text(win, wrap="word", height=12, width=48)
        box.insert("1.0", text)
        box.pack(fill="both", expand=True, padx=6, pady=6)
        box.tag_add("sel", "1.0", "end-1c")
        box.focus_set()
        tk.Button(win, text="Close", command=win.destroy, padx=16, pady=6).pack(pady=(0, 6))

    def copy_selection(self):
        text = self._extract() or self.selected_text      # always re-read the live selection
        if not text.strip():
            self.status_var.set("Select some text before copying")
            return
        self.selected_text = text
        how = self._to_clipboard(text)
        if how:
            snippet = text.strip().replace("\n", " ")[:45]
            self.status_var.set(f"Copied {len(text)} characters: {snippet}")
        else:
            self.status_var.set("No clipboard available - the text is shown so you can copy it by hand")
            self._show_text_dialog(text)
