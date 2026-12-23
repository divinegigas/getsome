"""Settings → On Demand → "Sort titles…": move a title into the finer genre rows you want by hand.

On Demand puts every title in rows like Treasure hunts or Martial arts by itself (getsome/subgenres.py).
When one lands wrong, pick it here and tick the rows it belongs in. The choice is saved in the app's own
data folder (ondemand_subgenres.json), never in the media or its NFO files, and "Back to automatic"
undoes it. TV mode picks it up the next time On Demand opens.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QVBoxLayout,
)

from .. import ondemand, subgenres
from .dialogs import button, h2, hint


class SubgenreDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sort titles into On Demand rows")
        self.resize(1000, 680)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.items = sorted(ondemand.catalog().get("items") or [], key=lambda i: i["title"].lower())
        finally:
            QApplication.restoreOverrideCursor()
        self.ov = subgenres.overrides()
        lay = QVBoxLayout(self)
        lay.addWidget(h2("Sort titles"))
        lay.addWidget(hint("On Demand sorts every title into finer rows (Treasure hunts, Martial arts, Food and "
                           "cooking…) from its genres, tags and plot. If one lands in the wrong rows, pick it and "
                           "tick the rows it belongs in. Your genre tags and files aren't changed."))
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a title…")
        self.search.textChanged.connect(self._fill)
        left.addWidget(self.search)
        self.titles = QListWidget()
        self.titles.currentItemChanged.connect(self._pick)
        left.addWidget(self.titles, 1)
        body.addLayout(left, 1)
        right = QVBoxLayout()
        self.auto = hint("")
        right.addWidget(self.auto)
        self.rows = QListWidget()
        for name in subgenres.NAMES:
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            self.rows.addItem(it)
        right.addWidget(self.rows, 1)
        btns = QHBoxLayout()
        self.save_b = button("Save for this title", "primary")
        self.save_b.clicked.connect(self._save)
        self.reset_b = button("Back to automatic")
        self.reset_b.clicked.connect(self._reset)
        close = button("Close")
        close.clicked.connect(self.accept)
        btns.addWidget(self.save_b)
        btns.addWidget(self.reset_b)
        btns.addStretch(1)
        btns.addWidget(close)
        right.addLayout(btns)
        body.addLayout(right, 1)
        lay.addLayout(body, 1)
        if not self.items:
            lay.addWidget(QLabel("No titles yet: add library folders and press Rescan in “Add shows” first."))
        self._fill()

    def _label(self, it: dict) -> str:
        kind = "Show" if it["kind"] == "show" else "Film"
        mark = "  ✎" if it["id"] in self.ov else ""
        year = f" ({it['year']})" if it.get("year") else ""
        return f"{it['title']}{year}  ·  {kind}{mark}"

    def _fill(self) -> None:
        q = self.search.text().strip().lower()
        cur = self._current()
        self.titles.clear()
        for it in self.items:
            if q and q not in it["title"].lower():
                continue
            row = QListWidgetItem(self._label(it))
            row.setData(Qt.UserRole, it["id"])
            self.titles.addItem(row)
            if cur and it["id"] == cur["id"]:
                self.titles.setCurrentItem(row)
        self._pick()

    def _current(self) -> dict | None:
        row = self.titles.currentItem() if hasattr(self, "titles") else None
        if row is None:
            return None
        iid = row.data(Qt.UserRole)
        return next((i for i in self.items if i["id"] == iid), None)

    def _pick(self, *_a) -> None:
        it = self._current()
        on = bool(it)
        self.rows.setEnabled(on)
        self.save_b.setEnabled(on)
        self.reset_b.setEnabled(on and it["id"] in self.ov)
        if not it:
            self.auto.setText("Pick a title on the left.")
            return
        auto = subgenres.classify(it)
        chosen = self.ov.get(it["id"], auto)
        self.auto.setText(("Your choice (saved). " if it["id"] in self.ov else "")
                          + "Automatic: " + (", ".join(auto) if auto else "none"))
        for i in range(self.rows.count()):
            r = self.rows.item(i)
            r.setCheckState(Qt.Checked if r.text() in chosen else Qt.Unchecked)

    def _save(self) -> None:
        it = self._current()
        if not it:
            return
        names = [self.rows.item(i).text() for i in range(self.rows.count())
                 if self.rows.item(i).checkState() == Qt.Checked]
        try:
            subgenres.set_override(it["id"], names)
        except OSError as e:
            QMessageBox.warning(self, "Couldn't save", str(e))
            return
        self.ov = subgenres.overrides()
        self.titles.currentItem().setText(self._label(it))
        self._pick()

    def _reset(self) -> None:
        it = self._current()
        if not it:
            return
        subgenres.set_override(it["id"], None)
        self.ov = subgenres.overrides()
        self.titles.currentItem().setText(self._label(it))
        self._pick()
