"""Detección de tablas para «Convertir a Markdown…».

pymupdf4llm solo reconoce tablas con todos los bordes dibujados; las demás (solo
rayas horizontales, cabecera de color o sin líneas, lo habitual en facturas e
informes) salían como texto corrido y se perdía qué valor era de qué columna.

Dos vías, en este orden:
1. Cuadrícula dibujada: las celdas las da `find_tables` de PyMuPDF.
2. Sin cuadrícula: filas de texto seguidas que comparten «calles» en blanco.

En la duda no se inventa una tabla: el texto a dos columnas y las listas se dejan
como estaban.
"""

from __future__ import annotations

import logging
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import pymupdf

log = logging.getLogger(__name__)

_NUMERIC = re.compile(r"^(?=.*\d)[\d\s.,:%€$£+\-–−/()]+$")
_BULLET = re.compile(r"^(?:[•●○◦▪■□–—\-*·✓➢]|[\[(]?(?:\d{1,3}(?:\.\d{1,3})*|[A-Za-z]|[ivxIVX]{1,5})[.):\]]+)$")
_MATH = re.compile(r"[\u0370-\u03ff\u2190-\u22ff\u2320-\u23ff\u27c0-\u27ef\ue000-\uf8ff\U0001d400-\U0001d7ff×=]")
_INF = 1e9


@dataclass(slots=True)
class _Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return self.y1 - self.y0


@dataclass(slots=True)
class Table:
    bbox: tuple[float, float, float, float]
    rows: list[list[str]]
    words: list[_Word] = field(default_factory=list)
    page: int = 0

    @property
    def cols(self) -> int:
        return len(self.rows[0])

    def continues(self, other: Table) -> bool:
        """`other`, en la página siguiente, tiene las mismas columnas en el mismo sitio."""
        return (
            self.cols == other.cols
            and abs(self.bbox[0] - other.bbox[0]) <= 12
            and abs(self.bbox[2] - other.bbox[2]) <= 25
        )

    def extend(self, other: Table) -> None:
        rows = other.rows[1:] if other.rows[0] == self.rows[0] else other.rows  # cabecera repetida
        self.rows.extend(rows)

    def to_markdown(self) -> str:
        def line(cells: Sequence[str]) -> str:
            return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"

        return "\n".join(
            [line(self.rows[0]), "|" + " --- |" * self.cols, *(line(r) for r in self.rows[1:])]
        )


def _lines(page: pymupdf.Page) -> list[dict[str, Any]]:
    data = page.get_text("dict", flags=pymupdf.TEXT_MEDIABOX_CLIP)
    return [ln for b in data["blocks"] for ln in b.get("lines", ())]


def line_directions(page: pymupdf.Page) -> list[tuple[float, float]]:
    """Dirección de cada línea de texto; (1, 0) es horizontal."""
    return [ln["dir"] for ln in _lines(page)]


def find_tables(page: pymupdf.Page) -> list[Table]:
    """Tablas de una página sin rotación, de arriba abajo."""
    words = [
        _Word(w[0], w[1], w[2], w[3], w[4])
        for w in page.get_text("words", flags=pymupdf.TEXT_MEDIABOX_CLIP)
        if w[4].strip() and w[3] > w[1]
    ]
    # Lo girado (sellos, márgenes) no forma parte de ninguna fila.
    turned = [pymupdf.Rect(ln["bbox"]) for ln in _lines(page) if ln["dir"][0] < 0.99]
    if turned:
        words = [w for w in words if not any(r.contains(((w.x0 + w.x1) / 2, w.yc)) for r in turned)]
    if len(words) < 4:
        return []
    tables, used = _grid_tables(page, words)
    rest = [w for w in words if id(w) not in used]
    rulings, grids = _rulings(page), [t.bbox for t in tables]
    for part in _split_columns(rest):
        tables += _open_tables(part, rulings, grids)
    return sorted(tables, key=lambda t: (t.bbox[1], t.bbox[0]))


# ----------------------------------------------------------- filas de texto
def _text_rows(words: Sequence[_Word]) -> list[list[_Word]]:
    """Agrupa las palabras en renglones, de arriba abajo."""
    rows: list[list[_Word]] = []
    for w in sorted(words, key=lambda w: w.yc):
        for row in reversed(rows[-3:]):
            ref = max(row, key=lambda o: o.h)
            if abs(ref.yc - w.yc) <= 0.4 * min(ref.h, w.h):
                row.append(w)
                break
        else:
            rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w.x0)
    return rows


def _height(row: Sequence[_Word]) -> float:
    return statistics.median(w.h for w in row)


def _segments(row: Sequence[_Word]) -> list[list[_Word]]:
    """Parte un renglón donde el hueco es claramente mayor que un espacio."""
    limit = 0.6 * _height(row)
    out = [[row[0]]]
    right = row[0].x1
    for w in row[1:]:
        if w.x0 - right > limit:
            out.append([w])
        else:
            out[-1].append(w)
        right = max(right, w.x1)
    return out


def _join(words: Sequence[_Word]) -> str:
    """Texto de una celda, con sus renglones unidos."""
    text = ""
    for row in _text_rows(words):
        line = " ".join(w.text for w in row)
        if re.search(r"[^\W\d_]-$", text) and line[:1].islower():
            text = text[:-1] + line  # palabra partida con guion
        else:
            text = f"{text} {line}" if text else line
    return re.sub(r"\s+", " ", text).strip()


def _bounds(words: Sequence[_Word]) -> tuple[float, float, float, float]:
    return (
        min(w.x0 for w in words), min(w.y0 for w in words),
        max(w.x1 for w in words), max(w.y1 for w in words),
    )


def _split_columns(words: Sequence[_Word]) -> list[list[_Word]]:
    """Separa el texto maquetado a dos columnas, para no leerlas como una tabla.

    Hay medianil si en varios renglones una misma calle deja texto largo a ambos lados.
    """
    rows = _text_rows(words)
    gaps: list[tuple[float, float]] = []
    for row in rows:
        segs = _segments(row)
        for k in range(1, len(segs)):
            # El tramo pegado a la calle, no la suma de celdas cortas de una tabla.
            if len(segs[k - 1]) >= 4 and len(segs[k]) >= 4:
                gaps.append((segs[k - 1][-1].x1, segs[k][0].x0))
    if len(gaps) < 5:
        return [list(words)]
    middle = statistics.median((a + b) / 2 for a, b in gaps)
    if sum(a < middle < b for a, b in gaps) < max(5, 0.6 * len(gaps)):
        return [list(words)]
    left: list[_Word] = []
    right: list[_Word] = []
    full: list[_Word] = []
    for row in rows:
        segs = _segments(row)
        split = any(a[-1].x1 < middle < b[0].x0 for a, b in zip(segs, segs[1:]))
        if split or row[-1].x1 < middle or row[0].x0 > middle:
            left += [w for w in row if w.x1 < middle]
            right += [w for w in row if w.x0 > middle]
        else:
            full += row
    return [p for p in (left, right, full) if p]


# ------------------------------------------------------- 1. cuadrícula dibujada
def _grid_tables(page: pymupdf.Page, words: Sequence[_Word]) -> tuple[list[Table], set[int]]:
    tables: list[Table] = []
    used: set[int] = set()
    try:
        found = page.find_tables(strategy="lines_strict").tables
    except Exception:  # dibujos raros: se sigue con la detección por texto
        log.exception("find_tables ha fallado")
        return tables, used
    for tab in found:
        if tab.col_count < 2:
            continue
        rows: list[list[list[_Word]]] = []
        mine: set[int] = set()
        for r in tab.rows:
            cells: list[list[_Word]] = []
            for rect in r.cells:
                inside = [] if rect is None else [
                    w for w in words
                    if id(w) not in used and id(w) not in mine
                    and rect[0] <= (w.x0 + w.x1) / 2 <= rect[2] and rect[1] <= w.yc <= rect[3]
                ]
                mine.update(id(w) for w in inside)
                cells.append(inside)
            rows += _split_tall_row(cells)
        texts = _compact([[_join(c) for c in row] for row in rows])
        if len(texts) < 2 or sum(sum(bool(c) for c in r) >= 2 for r in texts) < 2:
            continue
        used |= mine
        tables.append(Table(tuple(tab.bbox), texts, [w for w in words if id(w) in mine]))
    return tables, used


def _split_tall_row(cells: list[list[_Word]]) -> list[list[list[_Word]]]:
    """Una fila dibujada puede contener muchas (facturas con solo rayas verticales).

    Se parte si al menos dos columnas tienen un valor en cada renglón y una de
    ellas es numérica; si no, son celdas con el texto partido en varios renglones.
    """
    lines = _text_rows([w for c in cells for w in c])
    if len(lines) < 2:
        return [cells]
    owner = {id(w): i for i, c in enumerate(cells) for w in c}
    split: list[list[list[_Word]]] = []
    for line in lines:
        row: list[list[_Word]] = [[] for _ in cells]
        for w in line:
            row[owner[id(w)]].append(w)
        split.append(row)
    full = [i for i in range(len(cells)) if sum(bool(r[i]) for r in split) >= max(2, 0.7 * len(split))]
    numeric = [i for i in full if all(_NUMERIC.match(_join(r[i])) for r in split if r[i])]
    if len(full) < 2 or not numeric:
        return [cells]
    return _merge_wrapped(split, [])


def _compact(rows: list[list[str]]) -> list[list[str]]:
    """Quita filas y columnas vacías."""
    rows = [r for r in rows if any(r)]
    keep = [i for i in range(len(rows[0])) if any(r[i] for r in rows)] if rows else []
    return [[r[i] for i in keep] for r in rows] if len(keep) >= 2 else []


# ---------------------------------------------------------- 2. sin cuadrícula
Channels = list[tuple[float, float]]


def _gaps(segments: Sequence[Sequence[_Word]]) -> Channels:
    """Huecos en blanco de un renglón, con los márgenes como huecos infinitos."""
    out: Channels = []
    left = -_INF
    for seg in segments:
        out.append((left, min(w.x0 for w in seg)))
        left = max(w.x1 for w in seg)
    out.append((left, _INF))
    return out


def _intersect(a: Channels, b: Channels, width: float) -> Channels:
    out = [(max(x0, u0), min(x1, u1)) for x0, x1 in a for u0, u1 in b]
    return [(x0, x1) for x0, x1 in out if x1 - x0 >= width]


def _inner(channels: Channels) -> Channels:
    return [c for c in channels if c[0] > -_INF and c[1] < _INF]


def _survive(old: Channels, new: Channels) -> bool:
    """¿Siguen abiertas todas las calles interiores que ya había?"""
    return all(any(n[0] < o[1] and n[1] > o[0] for n in new) for o in _inner(old))


def _open_tables(
    words: Sequence[_Word], rulings: list[tuple[float, float, float]], avoid: list[tuple[float, float, float, float]]
) -> list[Table]:
    rows = _text_rows(words)
    segs = [_segments(r) for r in rows]
    tables: list[Table] = []
    i = 0
    while i < len(rows):
        if len(segs[i]) < 2:
            i += 1
            continue
        picked, channels = _grow(rows, segs, i, avoid)
        table = _build(rows, segs, picked, channels, rulings)
        if table is None:
            i += 1
        else:
            tables.append(table)
            i = picked[-1] + 1
    return tables


def _grow(
    rows: list[list[_Word]], segs: list[list[list[_Word]]], start: int,
    avoid: list[tuple[float, float, float, float]],
) -> tuple[list[int], Channels]:
    """Renglones seguidos desde `start` que respetan las mismas calles."""
    channels = _gaps(segs[start])
    picked = [start]
    pending: list[int] = []
    for j in range(start + 1, len(rows)):
        prev, row = rows[j - 1], rows[j]
        h = max(_height(prev), _height(row))
        top, bottom = max(w.y1 for w in prev), min(w.y0 for w in row)
        if bottom - top > 2.5 * h or any(top <= a[1] and a[3] <= bottom for a in avoid):
            break
        new = _intersect(channels, _gaps(segs[j]), 0.35 * h)
        if len(segs[j]) >= 2:
            if not _survive(channels, new):
                break
            channels = new
            picked += [*pending, j]
            pending = []
        else:
            # Un solo trozo: celda partida o título de sección, si la tabla sigue después.
            pending.append(j)
            if len(pending) > 3 or sum(not _survive(channels, _intersect(channels, _gaps(segs[k]), 0)) for k in pending) > 1:
                break
    # Al final solo se admite la continuación pegada de una celda.
    for j in pending:
        step = rows[j][0].yc - rows[picked[-1]][0].yc
        text = _join(rows[j])
        fits = _survive(channels, _intersect(channels, _gaps(segs[j]), 0))
        inner = _inner(channels)
        first = not inner or rows[j][0].x0 < inner[0][0]
        if j != picked[-1] + 1 or not fits or step > 1.3 * _height(rows[j]) or (first and not text[:1].islower()):
            break
        picked.append(j)
    return picked, channels


def _build(
    rows: list[list[_Word]], segs: list[list[list[_Word]]], picked: list[int],
    channels: Channels, rulings: list[tuple[float, float, float]],
) -> Table | None:
    cuts = [(a + b) / 2 for a, b in sorted(_inner(channels))]
    n = len(cuts) + 1
    multi = sum(len(segs[i]) >= 2 for i in picked)
    if n < 2 or multi < (3 if n == 2 else 2) or multi < 0.5 * len(picked):
        return None
    grid: list[list[list[_Word]]] = []
    for i in picked:
        cells: list[list[_Word]] = [[] for _ in range(n)]
        for seg in segs[i]:
            # Por trozo entero, no por palabra: un título que cruza columnas no se parte.
            crosses = any(seg[0].x0 < c < seg[-1].x1 for c in cuts)
            for w in seg:
                x = seg[0].x0 if crosses else (w.x0 + w.x1) / 2
                cells[sum(x > c for c in cuts)].append(w)
        grid.append(cells)
    words = [w for i in picked for w in rows[i]]
    bbox = _bounds(words)
    rules = _row_rules(rulings, bbox)
    if not _looks_tabular(grid, bool(rules)):
        return None
    merged = _merge_wrapped(grid, rules)
    texts = _compact([[_join(c) for c in row] for row in merged])
    if len(texts) < 2:
        return None
    return Table(bbox, texts, words)


def _looks_tabular(grid: list[list[list[_Word]]], ruled: bool) -> bool:
    """Descarta listas, fórmulas y texto maquetado en columnas."""
    n = len(grid[0])
    if not ruled:  # sin ninguna raya que la respalde, se exige más
        texts = [_join(c) for row in grid for c in row if c]
        if sum(bool(_MATH.search(t)) for t in texts) > 0.15 * len(texts):
            return False
        numeric = sum(bool(_NUMERIC.match(t)) for t in texts)
        if len(texts) < 0.6 * n * len(grid) and numeric < 0.3 * len(texts):
            return False
        if sum(len(t) == 1 and t.isalpha() for t in texts) >= 0.35 * len(texts):
            return False  # índices y variables de una fórmula
        if n == 2 and not numeric and sum(bool(r[0] and r[1]) for r in grid) < 4:
            return False
        if len(grid) == 2 and (len(texts) < 2 * n - 1 or not any(_NUMERIC.match(_join(c)) for c in grid[1] if c)):
            return False
        if not all(_aligned([row[c] for row in grid if row[c]]) for c in range(n)):
            return False
    prose = 0
    for c in range(n):
        cells = [row[c] for row in grid if row[c]]
        if not cells:
            continue
        x0, x1 = min(k[0].x0 for k in cells), max(k[-1].x1 for k in cells)
        fill = statistics.mean((k[-1].x1 - k[0].x0) / max(x1 - x0, 1.0) for k in cells)
        if statistics.mean(len(k) for k in cells) >= 4 and fill > 0.7:
            prose += 1
    if prose >= 2:
        return False
    if n == 2:
        first = [_join(row[0]) for row in grid if row[0]]
        if first and sum(bool(_BULLET.match(t)) for t in first) >= 0.6 * len(first):
            return False
        # Una columna de texto con algo suelto al lado (notas, números de ecuación).
        if prose and sum(bool(r[0] and r[1]) for r in grid) < 0.6 * len(grid):
            return False
    return True


def _aligned(cells: list[list[_Word]]) -> bool:
    """¿Comparten borde izquierdo, derecho o centro la mayoría de las celdas?"""
    if len(cells) < 3:
        return True
    tol = 0.35 * _height([w for c in cells for w in c])
    for edge in (
        [c[0].x0 for c in cells], [c[-1].x1 for c in cells], [(c[0].x0 + c[-1].x1) / 2 for c in cells]
    ):
        # La cabecera suele ir alineada de otra forma que los datos.
        if max(sum(abs(e - ref) <= tol for e in edge) for ref in edge) >= 0.6 * len(cells):
            return True
    return False


def _rulings(page: pymupdf.Page) -> list[tuple[float, float, float]]:
    """Rayas horizontales y bordes de fondos: (y, x0, x1)."""
    out: list[tuple[float, float, float]] = []
    try:
        for d in page.get_cdrawings():
            for it in d["items"]:
                if it[0] == "l" and abs(it[1][1] - it[2][1]) < 0.5:
                    out.append((it[1][1], min(it[1][0], it[2][0]), max(it[1][0], it[2][0])))
                elif it[0] == "re":
                    x0, y0, x1, y1 = it[1]
                    out += [(y0, x0, x1), (y1, x0, x1)] if y1 - y0 > 2 else [((y0 + y1) / 2, x0, x1)]
    except Exception:
        log.exception("No se pudieron leer los dibujos de la página")
    return out


def _row_rules(rulings: list[tuple[float, float, float]], bbox: tuple[float, float, float, float]) -> list[float]:
    """Alturas con una raya que cruza (casi) toda la tabla."""
    x0, y0, x1, y1 = bbox
    out: list[float] = []
    inside = sorted(r for r in rulings if y0 < r[0] < y1 and r[2] > x0 and r[1] < x1)
    k = 0
    while k < len(inside):
        group = [r for r in inside[k:] if r[0] - inside[k][0] <= 2]
        covered, right = 0.0, x0
        for _, a, b in sorted(group, key=lambda r: r[1]):
            covered += max(0.0, min(b, x1) - max(a, right))
            right = max(right, min(b, x1))
        if covered >= 0.6 * (x1 - x0):
            out.append(statistics.mean(r[0] for r in group))
        k += len(group)
    return out


def _merge_wrapped(grid: list[list[list[_Word]]], rules: list[float]) -> list[list[list[_Word]]]:
    """Une los renglones que son la misma fila (celdas con el texto partido)."""

    def middle(row: list[list[_Word]]) -> float:
        return statistics.median(w.yc for c in row for w in c)

    def height(row: list[list[_Word]]) -> float:
        return _height([w for c in row for w in c])

    def filled(row: list[list[_Word]]) -> set[int]:
        return {i for i, c in enumerate(row) if c}

    most = max(len(filled(r)) for r in grid)
    ys = [middle(r) for r in grid]
    by_rules = len(rules) >= 2 and len(rules) + 1 >= 0.5 * sum(len(filled(r)) == most for r in grid)
    anchors = [y for y, r in zip(ys, grid) if len(filled(r)) >= max(2, most - 1)]
    steps = [b - a for a, b in zip(anchors, anchors[1:])]
    typical = statistics.median(steps) if steps else 0.0

    out: list[list[list[_Word]]] = []
    for k, row in enumerate(grid):
        same = False
        if k:
            prev, step = out[-1], ys[k] - ys[k - 1]
            now = filled(row)
            if by_rules:
                same = not any(ys[k - 1] < y < ys[k] for y in rules)
            elif step < 0.7 * min(height(row), height(grid[k - 1])):
                same = True  # renglones a media altura: celdas centradas en vertical
            elif len(now) < most and not any(_NUMERIC.match(_join(row[i])) for i in now):
                partial = now <= filled(prev) and (now == {0} or 0 not in now)
                tight = step <= 0.8 * typical and step <= 1.35 * height(row)
                flows = all(_join(row[i])[:1].islower() for i in now)
                same = partial and (tight or flows)
        if same:
            out[-1] = [a + b for a, b in zip(out[-1], row)]
        else:
            out.append(row)
    return out
