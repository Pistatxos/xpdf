"""«Combinar PDF…»: junta varios archivos, uno detrás de otro, en un documento.

Los originales solo se leen. Se conservan formularios (los campos con el mismo
nombre se renombran para que no compartan valor), enlaces internos y marcadores.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pymupdf

from xpdf.core.commands import SnapshotCommand
from xpdf.core.document import Document, PageOrigin, SourceFile
from xpdf.core.errors import OpenError, XpdfError
from xpdf.core.signatures import is_signed

log = logging.getLogger(__name__)


class MergeError(XpdfError):
    """No se pudieron combinar los PDF, con mensaje para el usuario."""


def natural_order(paths: Iterable[Path]) -> list[Path]:
    """Por nombre, con los números en su orden: «2.pdf» antes que «10.pdf».

    El diálogo del sistema no garantiza ningún orden al elegir varios archivos.
    """

    def key(p: Path) -> tuple[list[tuple[int, int, str]], str]:
        parts = re.split(r"([0-9]+)", p.name.casefold())
        return [(0, int(s), "") if s.isdecimal() else (1, 0, s) for s in parts if s], str(p)

    return sorted(paths, key=key)


def open_sources(paths: Sequence[Path]) -> list[Document]:
    """Abre todos los PDF o ninguno: si alguno falla, el error los enumera."""
    docs: list[Document] = []
    errors: list[str] = []
    for path in paths:
        try:
            docs.append(Document.open(path))
        except OpenError as err:
            errors.append(str(err))
        except OSError as err:
            errors.append(f"No se pudo leer «{path.name}»: {err.strerror}.")
    if errors:
        close_all(docs)
        raise MergeError("\n".join([*errors, "", "No se ha combinado ningún archivo."]))
    return docs


def close_all(docs: Iterable[Document]) -> None:
    for d in docs:
        d.close()


def signed_names(docs: Iterable[Document]) -> list[str]:
    """Archivos con firma digital: al combinarlos, su firma deja de ser válida."""
    return [d.path.name for d in docs if d.path is not None and is_signed(d.raw)]


def combine(sources: Sequence[Document]) -> Document:
    """Documento nuevo, sin guardar, con todas las páginas. Cierra `sources`."""
    if not sources:
        raise MergeError("No hay archivos que combinar.")
    # Se parte del primero, y no de uno vacío, para conservar todo lo suyo.
    base, rest = sources[0], sources[1:]
    try:
        append(base, rest)
    except BaseException:
        base.close()
        raise
    finally:
        close_all(rest)
    base.detach()
    return base


def append(doc: Document, sources: Sequence[Document]) -> list[int]:
    """Añade al final las páginas de `sources`. Devuelve los índices nuevos."""
    start = doc.page_count
    toc = _toc(doc.raw, 0)
    extra: list[list[Any]] = []
    origins = list(doc.origins)
    index = max((o.source.index for o in origins), default=-1) + 1
    for n, src in enumerate(sources):
        offset = doc.page_count
        extra += _toc(src.raw, offset)
        doc.raw.insert_pdf(src.raw, widgets=True)
        path = src.path
        origin = SourceFile(path.name if path else "Sin título", path, index + n)
        origins += [PageOrigin(origin, i, src.page_count) for i in range(src.page_count)]
    doc.origins = origins
    if extra:  # sin marcadores nuevos, no se toca el índice que ya hubiera
        try:
            doc.raw.set_toc(toc + extra)
        except Exception:  # un índice mal formado no debe impedir combinar
            log.exception("No se pudieron combinar los marcadores")
    doc.touch()
    return list(range(start, doc.page_count))


def append_command(doc: Document, sources: Sequence[Document]) -> SnapshotCommand[list[int]]:
    label = "añadir PDF" if len(sources) == 1 else f"añadir {len(sources)} PDF"
    return SnapshotCommand(doc, label, lambda: append(doc, sources))


def _toc(raw: pymupdf.Document, offset: int) -> list[list[Any]]:
    """Marcadores de `raw` con las páginas desplazadas `offset`."""
    out: list[list[Any]] = []
    for level, title, page, dest in raw.get_toc(simple=False):
        if page > 0:
            page += offset
        entry: list[Any] = [level, title, page]
        kind = dest.get("kind")
        if kind in (pymupdf.LINK_GOTO, pymupdf.LINK_URI):
            dest = {k: v for k, v in dest.items() if k != "xref"}
            if kind == pymupdf.LINK_GOTO:
                dest["page"] = page - 1
            entry.append(dest)
        out.append(entry)
    return out
