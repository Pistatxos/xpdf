"""«Convertir a Markdown…»: pasa uno o varios PDF a archivos .md.

Usa pymupdf4llm (llega con PyMuPDF) sin `pymupdf.layout`: ese motor necesita
modelos de IA y onnxruntime, que no se incluyen en el ejecutable. Se desactiva
también en desarrollo para que el resultado sea el mismo que en la app.

Lee los archivos del disco y nunca sobrescribe un .md que ya exista. No hace
OCR: las páginas escaneadas sin capa de texto se cuentan y se avisa de ellas.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pymupdf
import pymupdf4llm

from xpdf.core.document import Document
from xpdf.core.errors import XpdfError

log = logging.getLogger(__name__)

#: Recibe el avance total (0.0–1.0) y el archivo en curso. Puede lanzar MarkdownCancelled.
Progress = Callable[[float, Path], None]

#: Parte del texto de la página que debe conservar el Markdown para darlo por bueno.
_MIN_TEXT = 0.9
_MARKUP = re.compile(r"</?(?:br|sup|sub|u|mark)>|\]\([^)]*\)")
_FENCE = re.compile(r"(^```.*?^```[^\n]*$)", re.M | re.S)


class MarkdownCancelled(Exception):
    """El usuario ha cancelado la conversión."""


@dataclass(frozen=True, slots=True)
class MarkdownResult:
    source: Path
    #: None si no se ha creado el archivo (ver `error`).
    target: Path | None
    #: Páginas (desde 1) sin texto: normalmente, escaneadas.
    empty_pages: tuple[int, ...] = ()
    error: str | None = None


def convert_files(paths: Sequence[Path], progress: Progress | None = None) -> list[MarkdownResult]:
    """Convierte cada PDF en un .md a su lado. Un PDF que falla no detiene el resto."""
    results: list[MarkdownResult] = []
    for i, path in enumerate(paths):

        def report(fraction: float, index: int = i, current: Path = path) -> None:
            if progress is not None:
                progress((index + fraction) / len(paths), current)

        try:
            results.append(_convert(path, report))
        except MarkdownCancelled:
            raise
        except XpdfError as exc:
            results.append(MarkdownResult(path, None, error=str(exc)))
        except OSError as exc:
            log.exception("Error de archivo convirtiendo %s", path)
            results.append(MarkdownResult(path, None, error=f"No se pudo guardar: {exc.strerror}."))
        except Exception:
            log.exception("Error convirtiendo %s a Markdown", path)
            results.append(MarkdownResult(path, None, error="No se pudo convertir."))
    return results


def _convert(path: Path, report: Callable[[float], None]) -> MarkdownResult:
    report(0.0)
    doc = Document.open(path)
    try:
        raw = doc.raw
        pymupdf4llm.use_layout(False)
        pymupdf.no_recommend_layout()  # sin el anuncio por consola
        # Los tamaños de título se deciden con el documento entero, no página a página.
        headers = pymupdf4llm.IdentifyHeaders(raw)
        parts: list[str] = []
        empty: list[int] = []
        for n in range(doc.page_count):
            if raw[n].get_text().strip():
                parts.append(_page_markdown(raw, n, headers))
            else:
                empty.append(n + 1)
            report((n + 1) / doc.page_count)
    finally:
        doc.close()
    if not any(parts):
        return MarkdownResult(
            path, None, tuple(empty), "No contiene texto: parece escaneado y xpdf no hace OCR."
        )
    target = _write_new(path, "\n\n".join(p for p in parts if p) + "\n")
    log.info("Convertido %s → %s", path, target)
    return MarkdownResult(path, target, tuple(empty))


def _page_markdown(raw: pymupdf.Document, n: int, headers: object) -> str:
    """Markdown de una página, sin perder texto.

    pymupdf4llm descarta sin avisar el texto que cae sobre un fondo (lo toma por
    un gráfico) y el girado o vertical. Si falta texto se reintenta sin analizar
    los gráficos y, si aún falta, se usa el texto plano por párrafos.
    """
    expected = _letters(raw[n].get_text())
    for ignore_graphics in (False, True):
        text = _tidy(pymupdf4llm.to_markdown(
            raw, pages=[n], hdr_info=headers, ignore_images=True, ignore_graphics=ignore_graphics
        ))
        if _letters(text) >= expected * _MIN_TEXT:
            return text
    log.info("Página %d: se usa texto plano, pymupdf4llm perdía contenido", n + 1)
    blocks = raw[n].get_text("blocks")
    return "\n\n".join(b[4].strip() for b in blocks if b[6] == 0 and b[4].strip())


def _letters(text: str) -> int:
    """Letras y cifras visibles: sin etiquetas HTML ni direcciones de enlaces."""
    return sum(c.isalnum() for c in _MARKUP.sub("", text))


def _tidy(md: str) -> str:
    """Une el formato que llega palabra a palabra y quita espacio sobrante."""
    chunks = _FENCE.split(md)
    for i in range(0, len(chunks), 2):  # los impares son bloques de código
        text = re.sub(r"(?<=[^\s*])\*\* \*\*(?=[^\s*])", " ", chunks[i])
        text = re.sub(r"(?<=[^\s_])_ _(?=[^\s_])", " ", text)
        text = re.sub(r"[ \t]+$", "", text, flags=re.M)
        chunks[i] = re.sub(r"\n{3,}", "\n\n", text)
    return "".join(chunks).strip()


def _write_new(source: Path, text: str) -> Path:
    """Escribe junto a `source`: «informe.md» o, si ya existe, «informe (2).md»…"""
    n = 1
    while True:
        target = source.with_name(f"{source.stem}.md" if n == 1 else f"{source.stem} ({n}).md")
        try:
            with target.open("x", encoding="utf-8", newline="\n") as f:
                f.write(text)
            return target
        except FileExistsError:
            n += 1


def format_results(results: Sequence[MarkdownResult]) -> str:
    """Resumen para el usuario."""
    done = [r for r in results if r.target is not None]
    failed = [r for r in results if r.target is None]
    lines: list[str] = []
    if len(done) == 1 and done[0].target is not None:
        lines.append(f"Creado «{done[0].target.name}» junto al PDF.")
    elif done:
        lines.append(f"Creados {len(done)} archivos Markdown, cada uno junto a su PDF.")
    partial = [r for r in done if r.empty_pages]
    if partial:
        lines += ["", "Páginas sin texto (escaneadas o en blanco), no incluidas:"]
        lines += [f"• {r.source.name}: {', '.join(map(str, r.empty_pages))}" for r in partial]
    if failed:
        lines += ["", "No convertidos:"] if lines else ["No convertidos:"]
        lines += [f"• {r.source.name}: {r.error}" for r in failed]
    return "\n".join(lines)
