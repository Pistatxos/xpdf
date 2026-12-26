from __future__ import annotations

import os
from pathlib import Path

import pymupdf
import pytest

from xpdf.core.document import Document
from xpdf.core.history import History
from xpdf.core.merge import MergeError, append_command, combine, natural_order, open_sources
from xpdf.core.pages import delete_command, move_command
from tests.visual import diff_ratio, render

SAMPLES = Path(__file__).parent / "samples"


def _pdf(path: Path, tag: str, pages: int = 2, toc: bool = False) -> Path:
    d = pymupdf.open()
    for i in range(pages):
        d.new_page(width=595, height=842).insert_text((72, 72), f"{tag}{i}", fontsize=20)
    if toc:
        d.set_toc([[1, f"Cap {tag}", 1], [2, f"Sub {tag}", pages]])
    path.parent.mkdir(parents=True, exist_ok=True)
    d.save(path)
    return path


def _labels(doc: Document) -> list[str]:
    return [str(p.get_text()).strip() for p in doc.raw]


def _origins(doc: Document) -> list[tuple[str, int]]:
    return [(o.source.name, o.page) for o in doc.origins]


def test_natural_order() -> None:
    names = ["10.pdf", "b.pdf", "2.pdf", "A.pdf", "a10.pdf", "a9.pdf"]
    got = [p.name for p in natural_order(Path(n) for n in names)]
    assert got == ["2.pdf", "10.pdf", "a9.pdf", "a10.pdf", "A.pdf", "b.pdf"]


def test_combine_new_document(tmp_path: Path) -> None:
    paths = [_pdf(tmp_path / "1" / "x.pdf", "A", toc=True), _pdf(tmp_path / "2" / "x.pdf", "B", 3, toc=True)]
    before = [p.read_bytes() for p in paths]
    doc = combine(open_sources(paths))
    assert doc.path is None and doc.is_combined
    assert _labels(doc) == ["A0", "A1", "B0", "B1", "B2"]
    # mismo nombre, pero orígenes distintos con su carpeta
    assert [o.source.path for o in doc.origins] == [paths[0]] * 2 + [paths[1]] * 3
    assert [o.source.index for o in doc.origins] == [0, 0, 1, 1, 1]
    out = tmp_path / "out.pdf"
    doc.save_as(out)
    saved = pymupdf.open(out)
    assert saved.get_toc() == [[1, "Cap A", 1], [2, "Sub A", 2], [1, "Cap B", 3], [2, "Sub B", 5]]
    assert [p.read_bytes() for p in paths] == before
    assert doc.is_combined  # tras guardar se siguen distinguiendo


def test_append_move_delete_undo_keep_origins(tmp_path: Path) -> None:
    doc = Document.open(_pdf(tmp_path / "a.pdf", "a"))
    h = History()
    sources = open_sources([_pdf(tmp_path / "b.pdf", "b"), _pdf(tmp_path / "c.pdf", "c", 1)])
    cmd = append_command(doc, sources)
    h.push(cmd)
    assert cmd.result == [2, 3, 4]
    h.push(move_command(doc, [3, 4], 0))
    h.push(delete_command(doc, [2]))

    def consistent() -> None:
        assert _labels(doc) == [f"{n[0]}{i}" for n, i in _origins(doc)]

    assert _labels(doc) == ["b1", "c0", "a1", "b0"]
    consistent()
    for _ in range(3):
        h.undo()
        consistent()
    assert _labels(doc) == ["a0", "a1"] and not doc.is_combined
    for _ in range(3):
        h.redo()
        consistent()
    assert _labels(doc) == ["b1", "c0", "a1", "b0"]


def test_same_file_twice_is_two_sources(tmp_path: Path) -> None:
    p = _pdf(tmp_path / "a.pdf", "a", 1)
    doc = combine(open_sources([p, p]))
    assert doc.is_combined and [o.source.index for o in doc.origins] == [0, 1]


def test_bad_files_are_listed_and_nothing_is_combined(tmp_path: Path) -> None:
    good = _pdf(tmp_path / "ok.pdf", "a")
    bad = tmp_path / "roto.pdf"
    bad.write_bytes(b"no es un pdf")
    locked = tmp_path / "clave.pdf"
    pymupdf.open(good).save(locked, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(MergeError) as err:
        open_sources([good, bad, locked])
    assert "roto.pdf" in str(err.value) and "clave.pdf" in str(err.value)


def test_form_fields_do_not_share_value(tmp_path: Path) -> None:
    form = SAMPLES / "form_irs_w9.pdf"
    doc = combine(open_sources([form, form]))
    out = tmp_path / "out.pdf"
    doc.save_as(out)
    saved = pymupdf.open(out)
    names = [w.field_name for p in saved for w in p.widgets()]
    assert saved.is_form_pdf and len(names) == 46
    first = {w.field_name for w in saved[0].widgets()}
    assert first.isdisjoint(w.field_name for w in saved[1].widgets())


def test_samples_render_the_same(sample) -> None:  # type: ignore[no-untyped-def]
    """Añadido detrás de otro PDF, cada página del corpus se ve igual."""
    doc = combine(open_sources([SAMPLES / "word_omb_memo.pdf", sample.path]))
    original = pymupdf.open(sample.path)
    start = doc.page_count - len(original)
    for i, page in enumerate(original):
        # con tolerancia: el suavizado de las letras varía ±1 según la caché de glifos
        assert diff_ratio(render(doc.raw, start + i), render(page)) == 0


# ------------------------------------------------------------------ interfaz
@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from xpdf.ui import main_window

    app = QApplication.instance() or QApplication([])
    ini = str(tmp_path / "ajustes.ini")
    monkeypatch.setattr(main_window, "QSettings", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(main_window.UpdateController, "schedule_startup_check", lambda self: None)
    win = main_window.MainWindow()
    yield win
    win.history.mark_clean()
    win.close()
    assert app is not None


def test_ui_combine_new_then_add_and_save(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from xpdf.ui import main_window

    # «<» no se admite en nombres de Windows
    a = _pdf(tmp_path / "1" / ("x.pdf" if os.name == "nt" else "x<b>.pdf"), "A")
    b = _pdf(tmp_path / "2" / "y.pdf", "B")
    assert window.combine_paths([b, a])  # se ordenan por nombre
    assert _labels(window.doc) == ["A0", "A1", "B0", "B1"]
    assert not window.history.is_clean and window.isWindowModified()
    items = [window.thumbs.item(i) for i in range(4)]
    assert items[0].background().color() == items[1].background().color() != items[2].background().color()
    assert str(b.parent) in items[2].toolTip() and "Página 1 de 2" in items[2].toolTip()
    assert "<b>.pdf" not in items[0].toolTip()  # nombre escapado

    window.thumbs.pagesMoved.emit([2], 0)
    assert "y.pdf" in window.thumbs.item(0).toolTip()
    # uno solo se añade al documento abierto, sin preguntar
    assert window.combine_paths([_pdf(tmp_path / "z.pdf", "C", 1)])
    assert _labels(window.doc) == ["B0", "A0", "A1", "B1", "C0"]
    window.undo()
    assert window.doc.page_count == 4 and window.thumbs.count() == 4

    out = tmp_path / "salida.pdf"
    asked: list[str] = []

    def fake_save(parent: object, title: str, suggested: str, flt: str) -> tuple[str, str]:
        asked.append(suggested)
        return str(out), ""

    monkeypatch.setattr(main_window.QFileDialog, "getSaveFileName", fake_save)
    assert window.save()
    assert asked[0].endswith("(combinado).pdf") and window.history.is_clean
    assert len(pymupdf.open(out)) == 4
    raw = out.read_bytes()
    assert b"y.pdf" not in raw


def test_ui_add_to_open_document_asks_before_overwriting(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    a, b, c = (_pdf(tmp_path / f"{n}.pdf", n) for n in "abc")
    assert window.combine_paths([a]) and window.doc.path == a and window.history.is_clean
    window._overwrite_ok = True
    monkeypatch.setattr(window, "_ask_combine_target", lambda n: None)
    assert not window.combine_paths([b, c]) and window.doc.page_count == 2
    monkeypatch.setattr(window, "_ask_combine_target", lambda n: True)
    assert window.combine_paths([b, c]) and window.doc.page_count == 6
    assert window.doc.path == a and not window._overwrite_ok
    assert window.thumbs.selected_pages() == [2, 3, 4, 5]
    window.history.mark_clean()
    monkeypatch.setattr(window, "_ask_combine_target", lambda n: False)
    assert window.combine_paths([b, c]) and window.doc.page_count == 4 and window.doc.path is None


def test_ui_error_leaves_document_untouched(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    errors: list[str] = []
    monkeypatch.setattr(window, "_error", lambda title, msg: errors.append(msg))
    window.open_path(_pdf(tmp_path / "a.pdf", "a"))
    bad = tmp_path / "roto.pdf"
    bad.write_bytes(b"nada")
    assert not window.combine_paths([bad])
    assert "roto.pdf" in errors[0] and window.doc.page_count == 2 and window.history.is_clean
