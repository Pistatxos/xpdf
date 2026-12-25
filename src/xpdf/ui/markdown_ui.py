"""«Convertir a Markdown…»: elegir uno o varios PDF y convertirlos en segundo plano."""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, Qt, QThread, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog, QWidget

from xpdf.core.markdown import MarkdownCancelled, MarkdownResult, convert_files, format_results

log = logging.getLogger(__name__)

PDF_FILTER = "Documentos PDF (*.pdf)"
_TITLE = "Convertir a Markdown"


class _Worker(QObject):
    progressed = Signal(int, str)
    finished = Signal()

    def __init__(self, paths: Sequence[Path]) -> None:
        super().__init__()
        self._paths = paths
        self.cancel_event = threading.Event()
        self.results: list[MarkdownResult] | None = None
        self.failed = False

    def _progress(self, fraction: float, path: Path) -> None:
        if self.cancel_event.is_set():
            raise MarkdownCancelled()
        self.progressed.emit(int(fraction * 100), path.name)

    @Slot()
    def run(self) -> None:
        try:
            self.results = convert_files(self._paths, self._progress)
        except MarkdownCancelled:
            pass
        except Exception:  # nunca mostrar trazas al usuario
            log.exception("Error inesperado convirtiendo a Markdown")
            self.failed = True
        finally:
            self.finished.emit()


class _ProgressDialog(QProgressDialog):
    @Slot(int, str)
    def show_progress(self, percent: int, name: str) -> None:
        if not self.wasCanceled():
            self.setLabelText(f"Convirtiendo «{name}»…")
            self.setValue(percent)


def convert_with_progress(parent: QWidget, paths: Sequence[Path]) -> list[MarkdownResult] | None:
    """Convierte `paths` con barra de progreso. None si se cancela o falla."""
    progress = _ProgressDialog("Convirtiendo…", "Cancelar", 0, 100, parent)
    progress.setWindowTitle(_TITLE)
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(300)
    progress.setAutoClose(False)
    progress.setAutoReset(False)
    progress.setValue(0)

    thread = QThread(parent)
    worker = _Worker(paths)
    worker.moveToThread(thread)
    loop = QEventLoop(parent)
    worker.progressed.connect(progress.show_progress)
    worker.finished.connect(loop.quit)
    # Directa: el hilo del worker está ocupado y no atendería una señal en cola.
    progress.canceled.connect(worker.cancel_event.set, Qt.ConnectionType.DirectConnection)
    thread.started.connect(worker.run)
    thread.start()
    loop.exec()
    thread.quit()
    thread.wait()
    progress.close()
    progress.deleteLater()
    thread.deleteLater()
    if worker.failed:
        QMessageBox.warning(parent, _TITLE, "Error inesperado al convertir. Consulta el registro.")
    return worker.results


def run_markdown_dialog(parent: QWidget, start: str) -> list[Path]:
    """Pide los PDF, los convierte y muestra el resumen. Devuelve los PDF elegidos."""
    names, _ = QFileDialog.getOpenFileNames(
        parent, "Elige uno o varios PDF para convertir a Markdown", start, PDF_FILTER
    )
    paths = [Path(n) for n in names]
    if not paths:
        return []
    results = convert_with_progress(parent, paths)
    if results is not None:
        ok = all(r.target is not None for r in results)
        show = QMessageBox.information if ok else QMessageBox.warning
        show(parent, _TITLE, format_results(results))
    return paths
