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
