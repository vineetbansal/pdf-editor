import sys
from pathlib import Path

import fitz  # pymupdf
from PyQt6.QtCore import Qt, QSize, QPoint, QPointF
from PyQt6.QtGui import (
    QAction,
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtPdf import QPdfDocument
from PyQt6.QtPdfWidgets import QPdfView
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QSplitter,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

THUMB_W = 160
THUMB_H = 220
GRID_W = 190
GRID_H = 260

ZOOM_SCALES = [0.5, 0.75, 1.0, 1.25, 1.75]
ZOOM_DEFAULT = 2  # index of 1.0

# Stores (source_file_path, page_index_within_that_file) so the preview pane
# can open the right QPdfDocument regardless of how pages were merged.
SOURCE_ROLE = Qt.ItemDataRole.UserRole + 1

# Render at the highest zoom so thumbnails stay crisp when zoomed in.
_RENDER_SCALE = ZOOM_SCALES[-1]
RENDER_W = round(THUMB_W * _RENDER_SCALE)
RENDER_H = round(THUMB_H * _RENDER_SCALE)


class PageList(QListWidget):
    """Grid of page thumbnails with drag-and-drop reordering and a clear insert indicator."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._insert_index: int = -1
        self._dragged_rows: list[int] = []
        self._is_dragging: bool = False

        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(THUMB_W, THUMB_H))
        self.setGridSize(QSize(GRID_W, GRID_H))
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setSpacing(8)

    # ── drag events ───────────────────────────────────────────────────────

    def startDrag(self, supported_actions):
        self._dragged_rows = sorted(self.row(item) for item in self.selectedItems())
        self._is_dragging = True
        super().startDrag(supported_actions)
        self._is_dragging = False

    def dragEnterEvent(self, event):
        if event.source() is self:
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        new_index = self._drop_index(event.position().toPoint())
        if new_index != self._insert_index:
            self._insert_index = new_index
            self.viewport().update()
        event.accept()

    def dragLeaveEvent(self, event):
        self._insert_index = -1
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return

        insert_at = self._insert_index
        self._insert_index = -1
        self.viewport().update()

        rows = self._dragged_rows
        if not rows or insert_at < 0:
            return

        # Remove items back-to-front so earlier indices stay valid
        taken = [self.takeItem(r) for r in reversed(rows)]
        taken.reverse()  # restore original order

        # Adjust insertion point: items before it were removed
        insert_at -= sum(1 for r in rows if r < insert_at)

        for i, item in enumerate(taken):
            self.insertItem(insert_at + i, item)
            item.setSelected(True)

        # Use CopyAction so Qt's startDrag doesn't call clearOrRemove() on the
        # source rows after we've already moved items ourselves with takeItem().
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    # ── drop-position logic ───────────────────────────────────────────────

    def _drop_index(self, pos: QPoint) -> int:
        count = self.count()
        if count == 0:
            return 0

        # Cursor is to the left of item 0's rect → always insert at start.
        if pos.x() <= self.visualItemRect(self.item(0)).left():
            return 0

        # 1. Find the row (by y) whose center is closest to the cursor.
        nearest_y = min(
            (self.visualItemRect(self.item(i)).center().y() for i in range(count)),
            key=lambda cy: abs(cy - pos.y()),
        )

        # 2. Collect items on that row.
        row_items = [
            i for i in range(count)
            if abs(self.visualItemRect(self.item(i)).center().y() - nearest_y)
            < self.gridSize().height() // 4
        ]

        # 3. Insertion point = first item whose center is to the right of cursor.
        for i in row_items:
            if pos.x() <= self.visualItemRect(self.item(i)).center().x():
                return i

        # Cursor is past all items on this row → insert after last item of row.
        return row_items[-1] + 1

    # ── insertion-line painting ───────────────────────────────────────────

    def paintEvent(self, event):
        super().paintEvent(event)

        idx = self._insert_index
        count = self.count()
        if idx < 0 or count == 0:
            return

        painter = QPainter(self.viewport())
        pen = QPen(QColor("#1565C0"), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        gap = self.spacing() // 2 + 2

        if idx == 0:
            ref = self.visualItemRect(self.item(0))
            # ref.left() is 0 (flush with viewport edge) so subtracting gap
            # would go negative; clamp so the line stays visible.
            x = max(2, ref.left() - gap)
        elif idx >= count:
            ref = self.visualItemRect(self.item(count - 1))
            x = ref.right() + gap
        else:
            prev = self.visualItemRect(self.item(idx - 1))
            curr = self.visualItemRect(self.item(idx))
            if abs(prev.center().y() - curr.center().y()) < 5:
                # Same row: midpoint between the two items
                x = (prev.right() + curr.left()) // 2
                ref = curr
            else:
                # Row break: draw after the last item on the previous row
                ref = prev
                x = prev.right() + gap

        painter.drawLine(x, ref.top(), x, ref.bottom())
        # Small arrowhead pointing down from the top of the line
        painter.drawLine(x - 5, ref.top() + 8, x, ref.top())
        painter.drawLine(x + 5, ref.top() + 8, x, ref.top())
        painter.end()

    # ── explicit move ─────────────────────────────────────────────────────

    def move_selected(self, direction: int):
        """Shift selected pages left (−1) or right (+1) by one position."""
        selected = sorted(self.selectedItems(), key=self.row)
        if not selected:
            return
        rows = [self.row(item) for item in selected]
        count = self.count()
        if direction < 0 and rows[0] == 0:
            return
        if direction > 0 and rows[-1] == count - 1:
            return
        if direction < 0:
            for row in rows:
                item = self.takeItem(row)
                self.insertItem(row - 1, item)
                item.setSelected(True)
        else:
            for row in reversed(rows):
                item = self.takeItem(row)
                self.insertItem(row + 1, item)
                item.setSelected(True)


class PDFEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.doc: fitz.Document | None = None
        self.pdf_path: str | None = None
        self._zoom_idx = ZOOM_DEFAULT
        self._pdf_docs: dict[str, QPdfDocument] = {}
        self._setup_ui()

    # ── UI setup ──────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setWindowTitle("PDF Page Editor")
        self.setMinimumSize(900, 650)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.setCentralWidget(splitter)

        # ── left pane: thumbnail grid ──
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)

        self._empty_label = QLabel("Open a PDF to get started  (Ctrl+O)")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setStyleSheet("color: #888; font-size: 16px;")
        left_layout.addWidget(self._empty_label)

        self._list = PageList()
        self._list.hide()
        self._list.currentItemChanged.connect(self._on_page_selected)
        left_layout.addWidget(self._list)

        splitter.addWidget(left)

        # ── right pane: full-page preview ──
        self._pdf_view = QPdfView(self)
        self._pdf_view.setPageMode(QPdfView.PageMode.SinglePage)
        self._pdf_view.setZoomMode(QPdfView.ZoomMode.FitInView)
        splitter.addWidget(self._pdf_view)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        tb = QToolBar()
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(tb)

        act_open = QAction("Open PDF", self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self.open_pdf)
        tb.addAction(act_open)

        self._act_insert = QAction("Insert PDF", self)
        self._act_insert.setShortcut(QKeySequence("Ctrl+I"))
        self._act_insert.setToolTip(
            "Insert pages from another PDF after the selected page  (Ctrl+I)"
        )
        self._act_insert.triggered.connect(self.insert_pdf)
        self._act_insert.setEnabled(False)
        tb.addAction(self._act_insert)

        tb.addSeparator()

        self._act_zoom_out = QAction("−", self)
        self._act_zoom_out.setShortcut(QKeySequence("Ctrl+-"))
        self._act_zoom_out.setToolTip("Zoom out  (Ctrl+−)")
        self._act_zoom_out.triggered.connect(self._zoom_out)
        tb.addAction(self._act_zoom_out)

        self._act_zoom_in = QAction("+", self)
        self._act_zoom_in.setShortcut(QKeySequence("Ctrl+="))
        self._act_zoom_in.setToolTip("Zoom in  (Ctrl++)")
        self._act_zoom_in.triggered.connect(self._zoom_in)
        tb.addAction(self._act_zoom_in)

        tb.addSeparator()

        # These actions are keyboard-only (not shown in toolbar).
        self._act_delete = QAction(self)
        self._act_delete.setShortcut(QKeySequence(Qt.Key.Key_Delete))
        self._act_delete.triggered.connect(self._delete_selected)
        self._act_delete.setEnabled(False)
        self.addAction(self._act_delete)

        self._act_move_left = QAction(self)
        self._act_move_left.setShortcut(QKeySequence("Ctrl+Left"))
        self._act_move_left.triggered.connect(lambda: self._list.move_selected(-1))
        self._act_move_left.setEnabled(False)
        self.addAction(self._act_move_left)

        self._act_move_right = QAction(self)
        self._act_move_right.setShortcut(QKeySequence("Ctrl+Right"))
        self._act_move_right.triggered.connect(lambda: self._list.move_selected(1))
        self._act_move_right.setEnabled(False)
        self.addAction(self._act_move_right)

        self._act_save = QAction("Save PDF", self)
        self._act_save.setShortcut(QKeySequence.StandardKey.Save)
        self._act_save.triggered.connect(self.save_pdf)
        self._act_save.setEnabled(False)
        tb.addAction(self._act_save)

        self._act_save_sep = QAction("Save as Separate Files", self)
        self._act_save_sep.setToolTip("Save each page as an individual PDF in a chosen folder")
        self._act_save_sep.triggered.connect(self.save_separate)
        self._act_save_sep.setEnabled(False)
        tb.addAction(self._act_save_sep)

        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._status.showMessage(
            "Ready — drag to reorder · Delete to remove · Ctrl+← / Ctrl+→ to nudge"
        )

    # ── thumbnail helper ──────────────────────────────────────────────────

    def _make_thumbnail(
        self,
        page_idx: int,
        source_path: str | None = None,
        source_page_idx: int | None = None,
    ) -> QListWidgetItem:
        page = self.doc[page_idx]
        scale = min(RENDER_W / page.rect.width, RENDER_H / page.rect.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB)
        samples = bytes(pix.samples)
        img = QImage(samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
        item = QListWidgetItem(QIcon(QPixmap.fromImage(img)), f"Page {page_idx + 1}")
        item.setData(Qt.ItemDataRole.UserRole, page_idx)
        item.setData(SOURCE_ROLE, (
            source_path if source_path is not None else self.pdf_path,
            source_page_idx if source_page_idx is not None else page_idx,
        ))
        item.setSizeHint(self._grid_size())
        return item

    def _icon_size(self) -> QSize:
        s = ZOOM_SCALES[self._zoom_idx]
        return QSize(round(THUMB_W * s), round(THUMB_H * s))

    def _grid_size(self) -> QSize:
        s = ZOOM_SCALES[self._zoom_idx]
        return QSize(round(GRID_W * s), round(GRID_H * s))

    # ── file operations ───────────────────────────────────────────────────

    def open_pdf(self):
        start_dir = str(Path(self.pdf_path).parent) if self.pdf_path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", start_dir, "PDF Files (*.pdf)")
        if not path:
            return
        try:
            doc = fitz.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"Could not open PDF:\n{exc}")
            return

        if self.doc:
            self.doc.close()
        self.doc = doc
        self.pdf_path = path
        self._pdf_docs.clear()
        self._pdf_view.setDocument(None)
        self._load_thumbnails()

    def insert_pdf(self):
        start_dir = str(Path(self.pdf_path).parent) if self.pdf_path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, "Insert Pages From PDF", start_dir, "PDF Files (*.pdf)"
        )
        if not path:
            return
        try:
            other = fitz.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"Could not open PDF:\n{exc}")
            return

        # Determine where in the list to insert (after last selected, else at end)
        selected = self._list.selectedItems()
        if selected:
            insert_after = max(self._list.row(item) for item in selected)
        else:
            insert_after = self._list.count() - 1

        # Append the other PDF's pages into self.doc (in memory) and note their indices
        first_new_idx = len(self.doc)
        self.doc.insert_pdf(other)
        other.close()
        n = len(self.doc) - first_new_idx

        progress = QProgressDialog(f"Loading {n} page(s)…", None, 0, n, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)

        for i in range(n):
            progress.setValue(i)
            QApplication.processEvents()
            item = self._make_thumbnail(first_new_idx + i, source_path=path, source_page_idx=i)
            self._list.insertItem(insert_after + 1 + i, item)

        progress.setValue(n)

        # Select the newly inserted pages so the user can see what was added
        self._list.clearSelection()
        for i in range(n):
            self._list.item(insert_after + 1 + i).setSelected(True)

        self._status.showMessage(
            f"Inserted {n} page(s) from {Path(path).name} "
            f"after position {insert_after + 1}"
        )

    def _load_thumbnails(self):
        n = len(self.doc)
        progress = QProgressDialog("Loading pages…", None, 0, n, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)

        self._list.clear()
        for i in range(n):
            progress.setValue(i)
            QApplication.processEvents()
            self._list.addItem(self._make_thumbnail(i))

        progress.setValue(n)

        self._empty_label.hide()
        self._list.show()
        for act in (
            self._act_insert,
            self._act_delete,
            self._act_move_left,
            self._act_move_right,
            self._act_save,
            self._act_save_sep,
        ):
            act.setEnabled(True)
        self.setWindowTitle(f"PDF Page Editor — {Path(self.pdf_path).name}")
        self._apply_zoom()
        self._status.showMessage(f"Loaded {n} pages")

    # ── page operations ───────────────────────────────────────────────────

    def _delete_selected(self):
        items = self._list.selectedItems()
        if not items:
            return
        for item in items:
            self._list.takeItem(self._list.row(item))
        remaining = self._list.count()
        self._status.showMessage(f"Removed {len(items)} page(s) — {remaining} remaining")
        if remaining == 0:
            self._list.hide()
            self._empty_label.setText("No pages remaining. Open a new PDF or save.")
            self._empty_label.show()

    # ── save ──────────────────────────────────────────────────────────────

    def save_pdf(self):
        if self._list.count() == 0:
            QMessageBox.warning(self, "Nothing to save", "All pages have been removed.")
            return

        stem = Path(self.pdf_path).stem if self.pdf_path else "output"
        start_dir = str(Path(self.pdf_path).parent) if self.pdf_path else str(Path.home())
        path, _ = QFileDialog.getSaveFileName(
            self, "Save PDF",
            str(Path(start_dir) / f"{stem}_edited.pdf"),
            "PDF Files (*.pdf)",
        )
        if not path:
            return

        new_doc = fitz.open()
        for i in range(self._list.count()):
            orig_idx = self._list.item(i).data(Qt.ItemDataRole.UserRole)
            new_doc.insert_pdf(self.doc, from_page=orig_idx, to_page=orig_idx)

        new_doc.save(path)
        new_doc.close()
        self._status.showMessage(f"Saved {self._list.count()} pages to {Path(path).name}")

    def save_separate(self):
        if self._list.count() == 0:
            QMessageBox.warning(self, "Nothing to save", "All pages have been removed.")
            return

        start_dir = str(Path(self.pdf_path).parent) if self.pdf_path else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Choose Output Folder", start_dir)
        if not folder:
            return

        n = self._list.count()
        width = len(str(n))  # zero-pad width based on total count
        stem = Path(self.pdf_path).stem if self.pdf_path else "page"

        progress = QProgressDialog("Saving pages…", None, 0, n, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)

        for i in range(n):
            progress.setValue(i)
            QApplication.processEvents()
            orig_idx = self._list.item(i).data(Qt.ItemDataRole.UserRole)
            out_path = Path(folder) / f"{stem}_{str(i + 1).zfill(width)}.pdf"
            page_doc = fitz.open()
            page_doc.insert_pdf(self.doc, from_page=orig_idx, to_page=orig_idx)
            page_doc.save(str(out_path))
            page_doc.close()

        progress.setValue(n)
        self._status.showMessage(f"Saved {n} file(s) to {Path(folder).name}/")

    # ── preview pane ──────────────────────────────────────────────────────

    def _on_page_selected(self, current: QListWidgetItem, _previous):
        if current is None or self._list._is_dragging:
            return
        source_path, source_page_idx = current.data(SOURCE_ROLE)
        if source_path not in self._pdf_docs:
            doc = QPdfDocument(self)
            doc.load(source_path)
            self._pdf_docs[source_path] = doc
        pdf_doc = self._pdf_docs[source_path]
        if self._pdf_view.document() is not pdf_doc:
            self._pdf_view.setDocument(pdf_doc)
        self._pdf_view.pageNavigator().jump(source_page_idx, QPointF())

    # ── zoom ──────────────────────────────────────────────────────────────

    def _zoom_in(self):
        if self._zoom_idx < len(ZOOM_SCALES) - 1:
            self._zoom_idx += 1
            self._apply_zoom()

    def _zoom_out(self):
        if self._zoom_idx > 0:
            self._zoom_idx -= 1
            self._apply_zoom()

    def _apply_zoom(self):
        icon_sz = self._icon_size()
        grid_sz = self._grid_size()
        self._list.setIconSize(icon_sz)
        self._list.setGridSize(grid_sz)
        for i in range(self._list.count()):
            self._list.item(i).setSizeHint(grid_sz)
        self._act_zoom_out.setEnabled(self._zoom_idx > 0)
        self._act_zoom_in.setEnabled(self._zoom_idx < len(ZOOM_SCALES) - 1)
        pct = round(ZOOM_SCALES[self._zoom_idx] * 100)
        self._status.showMessage(f"Zoom {pct}%")

    def closeEvent(self, event):
        if self.doc:
            self.doc.close()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = PDFEditor()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
