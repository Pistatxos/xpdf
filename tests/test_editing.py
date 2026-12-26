from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from xpdf.core.document import Document
from xpdf.core.editing import NewTextStyle, Span, TextEditing
from xpdf.core.errors import XpdfError
from xpdf.core.history import History

LOREM = (
    "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor "
    "incididunt ut labore et dolore magna aliqua."
)


def _doc(tmp_path: Path) -> Document:
    d = pymupdf.open()
    page = d.new_page()
    page.insert_htmlbox(
        pymupdf.Rect(72, 72, 400, 400),
        f"<p>{LOREM}</p><p>Segundo <b>párrafo</b> con negrita.</p>",
        css="* {font-family: sans-serif; font-size: 11px} p {margin-bottom: 10px}",
    )
    path = tmp_path / "in.pdf"
    d.save(path)
    return Document.open(path)


def test_paragraph_infos(tmp_path: Path) -> None:
    ed = TextEditing(_doc(tmp_path))
    paras = ed.paragraphs(0)
    assert [p.text for p in paras] == [LOREM, "Segundo párrafo con negrita."]
    second = paras[1]
    assert [second.styles[i].bold for _, i in second.spans] == [False, True, False]
    assert all(st.font_data for st in second.styles)
    hit = ed.paragraph_at(0, *second.line_rects[0][:2])
    assert hit is not None and hit.id == second.id


def test_edit_undo_redo_and_save(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    ed = TextEditing(doc)
    h = History()
    p = ed.paragraphs(0)[1]
    spans = [Span(t, i) for t, i in p.spans]
    spans[0] = Span("Primer ", spans[0].style)
    cmd = ed.edit_command(0, p.id, spans)
    h.push(cmd)
    assert cmd.result is not None and not cmd.result.substitutions
    assert ed.paragraphs(0)[1].text == "Primer párrafo con negrita."
    h.undo()
    assert ed.paragraphs(0)[1].text == "Segundo párrafo con negrita."
    h.redo()
    assert ed.paragraphs(0)[1].text == "Primer párrafo con negrita."
    out = tmp_path / "out.pdf"
    doc.save_as(out)
    reopened = TextEditing(Document.open(out))
    assert reopened.paragraphs(0)[1].text == "Primer párrafo con negrita."


def test_toggle_bold_and_size(tmp_path: Path) -> None:
    ed = TextEditing(_doc(tmp_path))
    p = ed.paragraphs(0)[1]
    spans = [Span(t, i, bold=True, size=14) for t, i in p.spans]
    History().push(ed.edit_command(0, p.id, spans))
    q = ed.paragraphs(0)[1]
    assert q.text == p.text
    assert all(q.styles[i].bold for _, i in q.spans)
    assert all(abs(q.styles[i].size - 14) < 0.1 for _, i in q.spans)


def test_add_text_command(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    ed = TextEditing(doc)
    h = History()
    h.push(ed.add_command(0, 100, 600, "Añadido ñ €", NewTextStyle("serif", 16, 0x0000FF, bold=True)))
    texts = [p.text for p in ed.paragraphs(0)]
    assert "Añadido ñ €" in texts
    new = next(p for p in ed.paragraphs(0) if p.text == "Añadido ñ €")
    st = new.styles[new.spans[0][1]]
    assert st.color == 0x0000FF and st.bold and st.font_class == "serif"
    h.undo()
    assert "Añadido ñ €" not in [p.text for p in ed.paragraphs(0)]


def test_render_without_hides_only_that_paragraph(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    ed = TextEditing(doc)
    p = ed.paragraphs(0)[0]
    full = doc.render_page(0, 1.0)
    masked = ed.render_without(0, p.id, 1.0)
    assert (masked.width, masked.height) == (full.width, full.height)
    assert masked.samples != full.samples
    # el documento real no cambia
    assert ed.paragraphs(0)[0].text == LOREM


def test_user_can_widen_and_narrow_the_box(tmp_path: Path) -> None:
    d = pymupdf.open()
    d.new_page().insert_htmlbox(
        pymupdf.Rect(72, 72, 400, 300), f"<p>{LOREM}</p>", css="* {font-family: sans-serif; font-size: 11px}"
    )
    path = tmp_path / "solo.pdf"
    d.save(path)
    ed = TextEditing(Document.open(path))
    h = History()
    p = ed.paragraphs(0)[0]
    n_lines = len(p.line_rects)
    x0, _, x1, _ = p.bbox
    # más estrecha: más líneas
    h.push(ed.edit_command(0, p.id, [Span(t, i) for t, i in p.spans], box=(x0, x0 + (x1 - x0) / 2)))
    q = ed.paragraphs(0)[0]
    assert q.text == p.text and len(q.line_rects) > n_lines
    assert q.bbox[2] <= x0 + (x1 - x0) / 2 + 1
    # más ancha: menos líneas
    h.push(ed.edit_command(0, q.id, [Span(t, i) for t, i in q.spans], box=(x0, 560)))
    r = ed.paragraphs(0)[0]
    assert r.text == p.text and len(r.line_rects) < len(q.line_rects) and r.bbox[2] > x1 + 50


def test_add_text_with_width_wraps(tmp_path: Path) -> None:
    ed = TextEditing(_doc(tmp_path))
    History().push(ed.add_command(0, 100, 600, "uno dos tres cuatro cinco seis siete", NewTextStyle(size=12), width=80))
    new = next(p for p in ed.paragraphs(0) if p.text.startswith("uno"))
    assert len(new.line_rects) >= 3 and new.bbox[2] <= 181


# ------------------------------------------------ el original no queda debajo
def test_superscript_and_mixed_sizes_leave_nothing_behind(tmp_path: Path) -> None:
    """Texto doble: la llamada inicial fijaba la altura de borrado de toda la línea."""
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 95), "1", fontsize=6)
    p.insert_text((76, 100), "Departamento de Historia", fontsize=12)
    path = tmp_path / "super.pdf"
    d.save(path)
    doc = Document.open(path)
    ed = TextEditing(doc)
    paras = ed.paragraphs(0)
    para = next(q for q in paras if "Departamento" in q.text)
    assert para.first_baseline == pytest.approx(100, abs=0.1)
    clean = ed.render_without(0, para.id, 2)
    assert min(clean.samples) > 250  # la página queda en blanco
    History().push(ed.edit_command(0, para.id, [Span("Cambiado", 0)]))
    assert str(doc.raw[0].get_text()).split() == ["Cambiado"]


def test_real_paragraph_with_references_is_not_duplicated() -> None:
    doc = Document.open(Path(__file__).parent / "samples" / "nonlatin_russian_wikipedia.pdf")
    ed = TextEditing(doc)
    para = next(q for q in ed.paragraphs(0) if "[65]" in q.text)
    before = str(doc.raw[0].get_text()).count("[65]")
    History().push(ed.edit_command(0, para.id, [Span(t, i) for t, i in para.spans]))
    assert str(doc.raw[0].get_text()).count("[65]") == before


def test_form_field_and_scan_text_are_refused(tmp_path: Path) -> None:
    text = "Texto que se ve en la imagen"
    field = pymupdf.open()
    w = pymupdf.Widget()
    w.field_name, w.field_type = "a", pymupdf.PDF_WIDGET_TYPE_TEXT
    w.rect, w.field_value = pymupdf.Rect(72, 90, 300, 110), text
    field.new_page().add_widget(w)
    plain = pymupdf.open()
    plain.new_page().insert_text((72, 100), text, fontsize=12)
    scan = pymupdf.open()
    page = scan.new_page()
    page.insert_text((72, 100), text, fontsize=12)
    page.insert_image(page.rect, pixmap=plain[0].get_pixmap(dpi=150))
    for i, d in enumerate((field, scan)):
        d.save(tmp_path / f"{i}.pdf")
        ed = TextEditing(Document.open(tmp_path / f"{i}.pdf"))
        with pytest.raises(XpdfError, match="no se puede editar"):
            ed.render_without(0, ed.paragraphs(0)[0].id, 1)
