"""view(), preview(), the selection helpers and the removal of pypdfcraft.open()."""
import pytest

import pypdfcraft as pdf

engine = pytest.mark.engine


# ------------------------------------------------------------------------------------------ open() is gone
def test_open_was_removed_with_a_helpful_message():
    assert not hasattr(pdf, "open")
    with pytest.raises(AttributeError, match="(?s)view.*preview.*load"):
        pdf.open("a.pdf")


def test_load_is_exported():
    assert callable(pdf.load) and pdf.load.__name__ == "load"


# ------------------------------------------------------------------------------------------ view()
@engine
def test_view_prints_text_of_every_page(sample, capsys):
    assert pdf.view(sample) is None
    out = capsys.readouterr().out
    assert out.startswith("in.pdf - 3 pages")
    assert "--- page 1 / 3 ---" in out and "Invoice 2023 total" in out
    assert "--- page 3 / 3 ---" in out and "Hello world across lines" in out


@engine
def test_view_some_pages_only(sample, capsys):
    pdf.view(sample, pages=[2])
    out = capsys.readouterr().out
    assert "Page two text" in out and "Invoice" not in out and "page 1" not in out
    pdf.view(sample, pages=3)
    assert "Hello world" in capsys.readouterr().out


@engine
def test_view_reports_pages_without_text(tmp_path, capsys):
    blank = pdf.run_tool("doc_create", **{"from": "blank", "pages": 1})
    d = pdf.document(blank["doc"])
    d.save(str(tmp_path / "blank.pdf"))
    d.close(discard_changes=True)
    pdf.view(str(tmp_path / "blank.pdf"))
    assert "No text found" in capsys.readouterr().out


@engine
def test_view_bad_page(sample):
    with pytest.raises(IndexError):
        pdf.view(sample, pages=[9])


# ------------------------------------------------------------------------------------------ selection helpers
@engine
def test_text_between_is_inclusive_order_independent_and_one_based(sample):
    """Regression: selecting text and copying it used to give '' (wrong TextRange use)."""
    with pdf.load(sample) as doc:
        first = doc.nearest_glyph(1, 72, 95)                 # inside "Invoice 2023 total"
        assert doc.text_between(1, 0, 6) == "Invoice"
        assert doc.text_between(1, 6, 0) == "Invoice"        # either order
        assert doc.text_between(2, 0, 3) == "Page"           # page numbers are 1-based
        assert doc.text_between(1, first, first)             # a single glyph is selectable
        with pytest.raises(IndexError):
            doc.text_between(9, 0, 1)


@engine
def test_rects_between_one_rect_per_line(sample):
    with pdf.load(sample) as doc:
        rects = doc.rects_between(1, 0, doc.glyph_count(1) - 1)
        assert len(rects) == 2 and all(len(r) == 4 and r[2] > r[0] for r in rects)


# ------------------------------------------------------------------------------------------ preview() window
def _display_ok():
    try:
        import tkinter

        from PIL import ImageTk  # noqa: F401
        r = tkinter.Tk()
        r.destroy()
        return True
    except Exception:                                       # noqa: BLE001  (no tkinter / Pillow / display)
        return False


@engine
@pytest.mark.skipif(not _display_ok(), reason="needs tkinter + Pillow + a display (try xvfb-run)")
def test_preview_select_copy_and_magnifier(sample):
    from pypdfcraft import core, viewer
    root = viewer._gui()[0].Tk()
    doc = core.load(sample)
    try:
        v = viewer._Viewer(root, doc, viewer._gui(), "t", 1)
        import time
        deadline = time.time() + 5
        while not v.pages[0].photo and time.time() < deadline:      # pages are rendered lazily, on a timer
            root.update()
            time.sleep(0.02)
        assert v.pages[0].photo
        v.toggle_mode()
        page = v.pages[0]
        s = page.scale
        cx, cy = page.x0 + 75 * s, page.y0 + 95 * s
        v.canvas.event_generate("<ButtonPress-1>", x=int(cx), y=int(cy - v.canvas.canvasy(0)))
        root.update()
        assert v._mag is not None                           # magnifier visible while selecting
        v.canvas.event_generate("<B1-Motion>", x=int(cx + 60 * s), y=int(cy - v.canvas.canvasy(0)))
        v.canvas.event_generate("<ButtonRelease-1>", x=int(cx + 60 * s), y=int(cy - v.canvas.canvasy(0)))
        root.update()
        assert v._mag is None and v.selected_text.strip()   # hidden after release, text extracted
        v.copy_btn.invoke()
        root.update()
        assert root.clipboard_get() == v.selected_text      # Copy button really copies it
        v.close()
    finally:
        doc.close(discard_changes=True)


@engine
def test_preview_explains_a_hollow_tk(sample, monkeypatch):
    """Pydroid 3 outside GUI mode: Tk() returns an object whose .tk is None -> clear error, document not leaked."""
    tkinter = pytest.importorskip("tkinter")
    pytest.importorskip("PIL.ImageTk")
    from pypdfcraft import core, errors

    class HollowTk:
        tk = None

    monkeypatch.setattr(tkinter, "Tk", HollowTk)
    before = len(core.documents())
    with pytest.raises(errors.PdfCraftError, match="import tkinter"):
        pdf.preview(sample)
    assert len(core.documents()) == before


# ------------------------------------------------------------------------------------------ read-aloud player
@engine
def test_read_aloud_show_opens_the_player(monkeypatch, sample):
    from pypdfcraft import viewer
    seen = {}
    monkeypatch.setattr(viewer, "preview", lambda src, pw=None, **kw: seen.update(src=src, **kw) or "window")
    assert pdf.read_aloud(sample, pages=[2, 3], rate=1.2, show=True) == "window"
    assert seen["autoplay"] is True and seen["page"] == 2 and seen["rate"] == 1.2


@engine
@pytest.mark.skipif(not _display_ok(), reason="needs tkinter + Pillow + a display (try xvfb-run)")
def test_player_play_pause_resume_skip_stop(sample):
    import threading
    import time

    from pypdfcraft import core, speech, viewer

    class Voice(speech.Backend):                            # a speech engine that "speaks" 0.5 s per paragraph
        name = "fake"

        def __init__(self):
            self.spoken, self.stops, self._ev = [], 0, threading.Event()

        def available(self):
            return True

        def speak(self, text, *, rate=1.0, **kw):
            self._ev.clear()
            self.spoken.append(text)
            self._ev.wait(0.5)

        def stop(self):
            self.stops += 1
            self._ev.set()

    root, doc, voice = viewer._gui()[0].Tk(), core.load(sample), Voice()

    def pump(secs):
        end = time.time() + secs
        while time.time() < end:
            root.update()
            time.sleep(0.02)

    def current():
        with v._rd_lock:
            return v._rd_cur[0] if v._rd_cur else None

    try:
        v = viewer._Viewer(root, doc, viewer._gui(), "t", 1, backend=voice)
        pump(0.3)
        assert v.rd_state == "idle" and v.play_btn.cget("text") == "Play"

        v.play_btn.invoke()                                 # Play
        pump(0.2)
        assert v.rd_state == "playing" and v.play_btn.cget("text") == "Pause"
        assert current() == 0 and len(v.canvas.find_withtag("rd")) >= 1      # paragraph highlighted on the page

        v.next_btn.invoke()                                 # Next skips a paragraph
        pump(0.2)
        assert current() == 1
        v.prev_btn.invoke()                                 # Prev goes back
        pump(0.2)
        assert current() == 0

        v.play_btn.invoke()                                 # Pause: the voice really stops, highlight stays
        pump(0.2)
        assert v.rd_state == "paused" and v.play_btn.cget("text") == "Resume" and voice.stops >= 1
        n = len(voice.spoken)
        pump(0.8)
        assert len(voice.spoken) == n                       # silent while paused
        assert len(v.canvas.find_withtag("rd")) >= 1

        v.play_btn.invoke()                                 # Resume restarts the same paragraph
        pump(0.2)
        assert v.rd_state == "playing" and current() == 0

        v.stop_btn.invoke()                                 # Stop clears everything
        pump(0.2)
        assert v.rd_state == "idle" and len(v.canvas.find_withtag("rd")) == 0
        v.close()
    finally:
        doc.close(discard_changes=True)


@engine
@pytest.mark.skipif(not _display_ok(), reason="needs tkinter + Pillow + a display (try xvfb-run)")
def test_player_without_a_speech_engine_explains_instead_of_crashing(sample, monkeypatch):
    import time

    from pypdfcraft import core, speech, viewer
    monkeypatch.setattr(speech, "_is_android", lambda: False)
    root, doc = viewer._gui()[0].Tk(), core.load(sample)
    try:
        v = viewer._Viewer(root, doc, viewer._gui(), "t", 1, backend="termux")   # not installed here
        v.play_btn.invoke()
        end = time.time() + 0.3
        while time.time() < end:
            root.update()
        assert v.rd_state == "idle" and v.status_var.get().startswith("Read aloud:")
        v.close()
    finally:
        doc.close(discard_changes=True)
