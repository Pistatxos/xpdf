from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from xpdf.core.markdown import convert_files
from xpdf.core.tables import find_tables

SAMPLES = Path(__file__).parent / "samples"
ROWS = [
    ["Producto", "Unidades", "Precio", "Total"],
    ["Mesa de roble", "12", "150,00 €", "1.800,00 €"],
    ["Silla", "", "45,50 €", "2.184,00 €"],
    ["Lámpara de pie con pantalla", "7", "89,90 €", "629,30 €"],
    ["Total", "19", "", "4.613,30 €"],
]


def _story(path: Path, css: str, rows: list[list[str]]) -> Path:
    html = "<h1>Informe</h1><p>Texto anterior a la tabla.</p><table>"
    for i, row in enumerate(rows):
        tag = "th" if i == 0 else "td"
        html += "<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in row) + "</tr>"
    html += "</table><p>Texto posterior a la tabla.</p>"
    story = pymupdf.Story(html, user_css="* {font-family: sans-serif; font-size: 10px} td, th {padding: 4px}" + css)
    writer = pymupdf.DocumentWriter(str(path))
    more = 1
    while more:
        dev = writer.begin_page(pymupdf.Rect(0, 0, 595, 842))
        more, _ = story.place(pymupdf.Rect(60, 60, 535, 780))
        story.draw(dev)
        writer.end_page()
    writer.close()
    return path


def _md_tables(path: Path) -> list[list[list[str]]]:
    target = convert_files([path])[0].target
    assert target is not None
    text = target.read_text("utf-8")
    assert "XPDFTABLA" not in text
    out: list[list[list[str]]] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("|"):
            if not inside:
                out.append([])
            if "---" not in line:
                out[-1].append([c.strip() for c in line.strip("|").split("|")])
        inside = line.startswith("|")
    return out


@pytest.mark.parametrize(
    "css",
    [
        "",
        "td, th {border: 1px solid black}",
        "td, th {border-bottom: 1px solid gray}",
        "th {background-color: #2255aa; color: white}",
        "td {background-color: #eeeeee} th {background-color: #cccccc}",
    ],
    ids=["sin-lineas", "cuadricula", "horizontales", "cabecera-color", "fondos"],
)
def test_table_styles(tmp_path: Path, css: str) -> None:
    pdf = _story(tmp_path / "t.pdf", css, ROWS)
    assert _md_tables(pdf) == [ROWS]
    text = (tmp_path / "t.md").read_text("utf-8")
    assert text.index("Texto anterior") < text.index("| Producto") < text.index("Texto posterior")


@pytest.mark.parametrize("css", ["", "td, th {border-bottom: 1px solid black}"])
def test_wrapped_cells_are_one_row(tmp_path: Path, css: str) -> None:
    long = (
        "Análisis de los procesos de la empresa durante el primer trimestre del año, con informe "
        "final y presentación al equipo directivo"
    )
    rows = [
        ["Concepto", "Descripción", "Importe"],
        ["Consultoría", long, "1.200,00 €"],
        ["Formación", "Curso para personal", "600,00 €"],
        ["Soporte", "", "300,00 €"],
    ]
    assert _md_tables(_story(tmp_path / "t.pdf", css, rows)) == [rows]


def test_table_across_pages_is_one(tmp_path: Path) -> None:
    rows = [ROWS[0]] + [[f"Artículo {i}", str(i), f"{i},00 €", f"{2 * i},00 €"] for i in range(1, 70)]
    pdf = _story(tmp_path / "t.pdf", "td, th {border: 1px solid black}", rows)
    source = pymupdf.open(pdf)
    assert len(source) > 1
    # Story puede dejarse las últimas filas: se compara con lo que hay en el PDF.
    written = sum(str(p.get_text()).count("Artículo") for p in source)
    assert written > 40
    (table,) = _md_tables(pdf)
    assert table[0] == ROWS[0]
    # ninguna fila perdida, duplicada ni desordenada
    assert table == rows[: written + 1]


def _invoice(path: Path, rotation: int = 0) -> Path:
    """Factura: recuadro con rayas verticales y sin rayas entre las líneas."""
    d = pymupdf.open()
    p = d.new_page()
    xs = [60, 250, 330, 430]
    p.draw_rect(pymupdf.Rect(60, 100, 530, 120))
    p.draw_rect(pymupdf.Rect(60, 120, 530, 400))
    for x in xs[1:]:
        p.draw_line((x, 100), (x, 400))
    body = [["Concepto", "Cant.", "Precio", "Importe"], ["Horas", "10", "40,00", "400,00"], ["Dominio", "1", "12,00", "12,00"]]
    for i, row in enumerate(body):
        for x, c in zip(xs, row):
            p.insert_text((x + 4, 114 + i * 20), c, fontsize=10)
    for i, (k, v) in enumerate([("Base imponible", "412,00"), ("IVA 21%", "86,52"), ("Total", "498,52")]):
        p.insert_text((360, 430 + i * 15), k, fontsize=10)
        p.insert_text((480, 430 + i * 15), v, fontsize=10)
    p.set_rotation(rotation)
    d.save(path)
    return path


@pytest.mark.parametrize("rotation", [0, 90])
def test_invoice(tmp_path: Path, rotation: int) -> None:
    lines, totals = _md_tables(_invoice(tmp_path / "f.pdf", rotation))
    assert lines == [["Concepto", "Cant.", "Precio", "Importe"], ["Horas", "10", "40,00", "400,00"], ["Dominio", "1", "12,00", "12,00"]]
    assert totals == [["Base imponible", "412,00"], ["IVA 21%", "86,52"], ["Total", "498,52"]]


def test_columns_and_lists_are_not_tables(tmp_path: Path) -> None:
    text = "El texto a dos columnas de una revista no es una tabla aunque los renglones coincidan. " * 6
    d = pymupdf.open()
    p = d.new_page()
    p.insert_textbox(pymupdf.Rect(60, 60, 285, 500), text, fontsize=10)
    p.insert_textbox(pymupdf.Rect(310, 60, 535, 500), text, fontsize=10)
    for i in range(5):
        p.insert_text((60, 560 + i * 15), f"{i + 1}.", fontsize=10)
        p.insert_text((85, 560 + i * 15), f"Elemento de la lista {i}", fontsize=10)
    d.save(tmp_path / "c.pdf")
    assert _md_tables(tmp_path / "c.pdf") == []


def test_no_false_tables_in_real_documents() -> None:
    """Corpus real sin tablas: memorandos, sentencias, artículos con fórmulas."""
    for name in (
        "word_omb_memo", "word_court_opinion_justified", "latex_revtex_twocol", "latex_lualatex_stix",
        "nonlatin_greek_wikipedia", "nonlatin_russian_wikipedia", "scan_ocr_omb_memo",
    ):
        for page in pymupdf.open(SAMPLES / f"{name}.pdf"):
            found = [t.rows for t in find_tables(page)]
            assert not found, f"{name}, página {page.number + 1}: {found}"


def test_filled_form_fields_are_kept(tmp_path: Path) -> None:
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 80), "Nombre", fontsize=11)
    w = pymupdf.Widget()
    w.field_name, w.field_type = "nombre", pymupdf.PDF_WIDGET_TYPE_TEXT
    w.rect, w.field_value = pymupdf.Rect(150, 66, 350, 86), "Marta Ruiz"
    p.add_widget(w)
    d.save(tmp_path / "f.pdf")
    target = convert_files([tmp_path / "f.pdf"])[0].target
    assert target is not None and target.read_text("utf-8").count("Marta Ruiz") == 1
