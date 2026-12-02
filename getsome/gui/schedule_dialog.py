"""Setup window → "Print schedule…": a channel's (or every channel's) schedule for a day, saved as a PDF and opened."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDateEdit, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QRadioButton, QVBoxLayout,
)

from .. import model, schedule_pdf
from .dialogs import button, h2, hint


def _save_dir() -> Path:
    for d in (Path.home() / "Documents", Path.home()):
        if d.is_dir():
            return d
    return Path.home()


class ScheduleDialog(QDialog):
    def __init__(self, channels: list[model.Channel], current: model.Channel | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Print schedule")
        self.setMinimumWidth(460)
        self.channels = sorted((c for c in channels if c.built_hash), key=lambda c: c.number)
        self.current = current if current is not None and current.built_hash else None
        lay = QVBoxLayout(self)
        lay.addWidget(h2("Print a schedule"))
        lay.addWidget(hint("The day's line-up as a PDF to read or print: every programme with its time, episode "
                           "and length."))

        row = QHBoxLayout()
        row.addWidget(QLabel("Day"))
        self.day = QComboBox()
        self.day.addItem("Today", 0)
        self.day.addItem("Tomorrow", 1)
        self.day.addItem("Another day…", -1)
        row.addWidget(self.day, 1)
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("ddd d MMM yyyy")
        self.date.setVisible(False)
        row.addWidget(self.date)
        self.day.currentIndexChanged.connect(lambda _i: self.date.setVisible(self.day.currentData() == -1))
        lay.addLayout(row)

        self.which = QButtonGroup(self)
        self.one = QRadioButton(f"Channel {self.current.number}  {self.current.name}" if self.current
                                else "This channel (pick one in the list first)")
        self.one.setEnabled(self.current is not None)
        self.all = QRadioButton(f"All channels ({len(self.channels)}), each on its own page")
        self.which.addButton(self.one)
        self.which.addButton(self.all)
        (self.one if self.current else self.all).setChecked(True)
        lay.addWidget(self.one)
        lay.addWidget(self.all)
        if not self.channels:
            lay.addWidget(hint("No channel is built yet: build one first (“Build all changed”)."))

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        self.go = button("Save PDF…", "primary")
        self.go.setEnabled(bool(self.channels))
        self.go.clicked.connect(self._make)
        btns.addWidget(self.go)
        lay.addLayout(btns)

    def _the_day(self) -> dt.date:
        n = self.day.currentData()
        if n == -1:
            return self.date.date().toPython()
        return dt.date.today() + dt.timedelta(days=int(n))

    def _make(self) -> None:
        day = self._the_day()
        chans = [self.current] if self.one.isChecked() and self.current else self.channels
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            listings = [schedule_pdf.listing(c.number, c.built_name or c.name, day) for c in chans]
        finally:
            QApplication.restoreOverrideCursor()
        if not any(lst.rows for lst in listings):
            QMessageBox.information(self, "Print schedule",
                                    f"Nothing is scheduled on {day.strftime('%A %-d %B')} yet. Schedules are built "
                                    "a few days ahead; pick an earlier day.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save the schedule as",
                                              str(_save_dir() / schedule_pdf.default_name(day, listings)),
                                              "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            schedule_pdf.write(Path(path), day, listings)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Print schedule", f"Couldn't save the PDF:\n{e}")
            return
        QApplication.restoreOverrideCursor()
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))     # opens in the PDF viewer, ready to print
        self.accept()
