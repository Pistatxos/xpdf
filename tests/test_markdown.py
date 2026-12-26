from __future__ import annotations

import os
from pathlib import Path

import pymupdf
import pytest

from xpdf.core.markdown import MarkdownCancelled, _letters, _tidy, convert_files, format_results


def _pdf(path: Path, *pages: str) -> Path:
    """Un PDF con una página por texto; «» deja la página sin texto."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=12)
    doc.save(path)
    doc.close()
    return path


def test_convert_several(tmp_path: Path) -> None:
    a = _pdf(tmp_path / "a.pdf", "Página uno: áéíóú ñ", "Página dos")
    b = _pdf(tmp_path / "b.pdf", "Otro documento")
    results = convert_files([a, b])
    assert [r.target for r in results] == [tmp_path / "a.md", tmp_path / "b.md"]
    text = (tmp_path / "a.md").read_text("utf-8")
    assert text.index("Página uno: áéíóú ñ") < text.index("Página dos")
    assert "Otro documento" in (tmp_path / "b.md").read_text("utf-8")
    assert "2 archivos" in format_results(results)


def test_never_overwrites(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "a.pdf", "Texto")
    (tmp_path / "a.md").write_text("mis notas", "utf-8")
    assert convert_files([pdf])[0].target == tmp_path / "a (2).md"
    assert (tmp_path / "a.md").read_text("utf-8") == "mis notas"


def test_bad_file_does_not_stop_the_rest(tmp_path: Path) -> None:
    bad = tmp_path / "malo.pdf"
    bad.write_bytes(b"no soy un pdf")
    locked = tmp_path / "clave.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(locked, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    doc.close()
    good = _pdf(tmp_path / "bueno.pdf", "Texto")
    results = convert_files([bad, locked, good])
    assert [r.target is not None for r in results] == [False, False, True]
    assert "contraseña" in (results[1].error or "")
    summary = format_results(results)
    assert "malo.pdf" in summary and "bueno.md" in summary


def test_pages_without_text(tmp_path: Path) -> None:
    mixed, scan = convert_files(
        [_pdf(tmp_path / "mixto.pdf", "Texto", ""), _pdf(tmp_path / "escaneado.pdf", "")]
    )
    assert mixed.target is not None and mixed.empty_pages == (2,)
    assert scan.target is None and "OCR" in (scan.error or "")
    assert not (tmp_path / "escaneado.md").exists()


def test_cancel(tmp_path: Path) -> None:
    def progress(fraction: float, path: Path) -> None:
        if fraction >= 0.5:
            raise MarkdownCancelled()

    pdfs = [_pdf(tmp_path / "a.pdf", "Uno"), _pdf(tmp_path / "b.pdf", "Dos")]
    with pytest.raises(MarkdownCancelled):
        convert_files(pdfs, progress)
    assert not (tmp_path / "b.md").exists()


def test_tidy_joins_word_by_word_format() -> None:
    assert _tidy("**Un** **título** y _dos_ _palabras_  \n\n\n\nfin") == (
        "**Un título** y _dos palabras_\n\nfin"
    )
    code = "```\na** **b\n\n\n\nc_ _d\n```"
    assert _tidy(code) == code


def test_table_and_headings(tmp_path: Path) -> None:
    pdf = tmp_path / "tabla.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Informe anual", fontsize=24)
    for i in range(6):
        page.insert_text((72, 110 + i * 16), "Texto normal del informe, en cuerpo once.", fontsize=11)
    for r in range(3):
        for c in range(2):
            rect = pymupdf.Rect(72 + c * 120, 240 + r * 24, 192 + c * 120, 264 + r * 24)
            page.draw_rect(rect)
            page.insert_text((rect.x0 + 6, rect.y0 + 16), f"F{r}C{c}", fontsize=11)
    doc.save(pdf)
    doc.close()
    convert_files([pdf])
    text = (tmp_path / "tabla.md").read_text("utf-8")
    assert "# " in text.split("Informe anual")[0]
    assert "| F1C0 | F1C1 |" in text


def test_samples(sample_copy, sample) -> None:  # type: ignore[no-untyped-def]
    """Ningún PDF del corpus real falla ni pierde texto."""
    source = sample_copy(sample)
    result = convert_files([source])[0]
    with pymupdf.open(source) as doc:
        expected = sum(_letters(page.get_text()) for page in doc)
    if expected:
        assert result.error is None and result.target is not None
        assert _letters(result.target.read_text("utf-8")) >= expected * 0.9


def test_ui_worker_converts_and_cancels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget

    from xpdf.ui import markdown_ui

    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    pdfs = [_pdf(tmp_path / f"{n}.pdf", f"Texto {n}") for n in "abc"]
    results = markdown_ui.convert_with_progress(parent, pdfs)
    assert results is not None and all(r.target for r in results)

    def cancelled(paths: object, progress: object) -> None:
        raise MarkdownCancelled()

    monkeypatch.setattr(markdown_ui, "convert_files", cancelled)
    assert markdown_ui.convert_with_progress(parent, pdfs) is None
    assert app is not None
