"""Dialogs: new-channel templates, show picker, library scan, build progress, settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from ..brand import restyle
from .. import paths  # noqa: E402
from .. import library, model, settings
from . import theme
from .workers import BuildWorker, ScanWorker


def h2(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setObjectName("h2")
    return lab


def hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    return lab


def enter_presses(dialog: QDialog, ok: QPushButton) -> None:
    """Make Enter press `ok` (the "continue" button) and nothing else in this dialog."""
    for b in dialog.findChildren(QPushButton):
        b.setAutoDefault(False)
        b.setDefault(False)
    ok.setAutoDefault(True)
    ok.setDefault(True)


def button(text: str, kind: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    return b


def choose_folder(parent, title: str, start: str = "") -> str | None:
    d = QFileDialog.getExistingDirectory(parent, title, start or str(Path.home()))
    return d or None


# ------------------------------------------------------------------ "is it on a channel?" dots

GREEN, YELLOW = "#7cff4f", "#ffd400"
_dots: dict[str, object] = {}


def _dot(color: str):
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

    if color not in _dots:
        pm = QPixmap(16, 16)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(2, 2, 12, 12)
        p.end()
        _dots[color] = QIcon(pm)
    return _dots[color]


def library_usage() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(show folder -> channels, movie file -> channels), e.g. ["5 Toon Zone", "7 Block Test (Saturday cartoons)"]."""
    shows: dict[str, list[str]] = {}
    movies: dict[str, list[str]] = {}

    def add(d: dict, key: str, label: str) -> None:
        if label not in d.setdefault(key, []):
            d[key].append(label)

    for c in model.load():
        name = f"{c.number} {c.name}"
        if c.kind != model.MOVIES:
            for sh in c.shows:
                add(shows, sh.folder, name)
        for m in c.movies:
            add(movies, m, name)
        for b in c.blocks:
            for sh in b.shows:
                add(shows, sh.folder, f"{name} ({b.name})")
            for m in b.movies:
                add(movies, m, f"{name} ({b.name})")
    return shows, movies


# ------------------------------------------------------------------ age ratings (from the NFOs)

# tier -> label in the "All ratings" filter
RATING_TIERS = {
    "family": "Family (G, TV-Y, TV-G)",
    "pg": "PG (PG, TV-PG)",
    "teen": "Teen (PG-13, TV-14)",
    "mature": "Mature (R, TV-MA, NC-17)",
    "none": "No rating",
}
from ..media_index import rating_tier  # noqa: E402  (shared with autopop)


_badges: dict[tuple[str, str], object] = {}
BADGE_SIZE = (82, 20)


def _badge(dot_color: str, rating: str):
    """The usage dot followed by the age rating in plain text, as one icon so the ratings line up
    like a column. Plain on purpose: colour stays the dots' job (on a channel or not)."""
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

    key = (dot_color, rating)
    if key not in _badges:
        w, h = BADGE_SIZE
        pm = QPixmap(w * 2, h * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(dot_color))
        p.drawEllipse(2, 4, 12, 12)
        from PySide6.QtWidgets import QApplication

        f = QFont()
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QApplication.palette().text().color())
        p.drawText(24, 0, w - 26, h, Qt.AlignLeft | Qt.AlignVCenter, rating or "–")
        p.end()
        _badges[key] = QIcon(pm)
    return _badges[key]


def rating_filter() -> QComboBox:
    box = QComboBox()
    box.addItem("All ratings", None)
    for tier, label in RATING_TIERS.items():
        box.addItem(label, tier)
    box.setToolTip("Age ratings come from your .nfo files (<mpaa>). “–” means the NFO has none.")
    return box


def rating_ok(it: QListWidgetItem, want) -> bool:
    return want is None or it.data(Qt.UserRole + 3) == want


def mark_usage(it: QListWidgetItem, channels: list[str] | None, rating: str = "") -> None:
    """Green dot + channel list on hover if it's on a channel already, yellow dot if not,
    then the age-rating badge."""
    it.setIcon(_badge(GREEN if channels else YELLOW, rating))
    tip = ("Playing on:\n" + "\n".join(f"•  {c}" for c in channels)) if channels else "Not on any channel yet"
    it.setToolTip(f"Rated {rating}\n{tip}" if rating else f"No rating in the NFO\n{tip}")
    it.setData(Qt.UserRole + 2, bool(channels))
    it.setData(Qt.UserRole + 3, rating_tier(rating))


def usage_filter() -> QComboBox:
    box = QComboBox()
    box.addItem("Everything", None)
    box.addItem("● Not on any channel yet", False)
    box.addItem("● Already on a channel", True)
    box.setItemIcon(1, _dot(YELLOW))
    box.setItemIcon(2, _dot(GREEN))
    box.setItemText(1, "Not on any channel yet")
    box.setItemText(2, "Already on a channel")
    box.setToolTip("Green dot: already on a channel (hover to see which). Yellow dot: not on any channel yet.")
    return box


def usage_ok(it: QListWidgetItem, want) -> bool:
    return want is None or bool(it.data(Qt.UserRole + 2)) == want


# ------------------------------------------------------------------ new channel


class NewChannelDialog(QDialog):
    """Pick a style and a number. The name comes at the end (NameChannelDialog), once there's content."""

    def __init__(self, channels: list[model.Channel], parent=None):
        super().__init__(parent)
        self.setWindowTitle("New channel")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.addWidget(theme.ChromeLabel("NEW CHANNEL", 26))
        lay.addWidget(h2("Pick a style"))
        self.group = QButtonGroup(self)
        for i, t in enumerate(model.TEMPLATES):
            b = theme.card_button(t.name, t.blurb)
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.group.button(0).setChecked(True)

        row = QHBoxLayout()
        row.addWidget(h2("Channel number"))
        self.number = QSpinBox()
        self.number.setRange(1, 999)
        self.number.setValue(model.next_free_number(channels))
        row.addWidget(self.number)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("You'll name the channel at the end, after picking what's on it."))
        self.error = QLabel("")
        self.error.setObjectName("warn")
        lay.addWidget(self.error)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        ok = button("Next: pick content", "primary")
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.channels = channels
        enter_presses(self, ok)
        self.number.setFocus()

    def _accept(self):
        if any(c.number == self.number.value() for c in self.channels):
            self.error.setText(f"Channel {self.number.value()} is taken.")
            return
        if model.builtin_name(self.number.value()):
            self.error.setText(f"Channel {self.number.value()} is {model.builtin_name(self.number.value())}. "
                               "Pick another number.")
            return
        self.accept()

    def result_channel(self) -> model.Channel:
        t = model.TEMPLATES[self.group.checkedId()]
        name, k = f"Channel {self.number.value()}", 2          # placeholder until NameChannelDialog
        while model.find(self.channels, name):
            name, k = f"Channel {self.number.value()} ({k})", k + 1
        return model.Channel(number=self.number.value(), name=name,
                             template=t.key, mode=t.mode, rotate_hours=t.rotate_hours,
                             kind=t.kind, start_mode=t.start_mode)


class NameChannelDialog(QDialog):
    """Last step of a new channel: its name, suggested from the first show or film added."""

    def __init__(self, ch: model.Channel, channels: list[model.Channel], suggestion: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Name your channel")
        self.setMinimumWidth(480)
        self.ch, self.channels = ch, channels
        base = suggestion or ch.name
        self.suggestion, k = base, 2                 # never suggest a name that's already taken
        while model.find(channels, self.suggestion) not in (None, ch):
            self.suggestion, k = f"{base} {k}", k + 1
        lay = QVBoxLayout(self)
        lay.addWidget(h2(f"Channel {ch.number}: name"))
        self.name = QLineEdit(self.suggestion)
        self.name.setPlaceholderText(self.suggestion)
        self.name.selectAll()                 # type to replace it, or just press Enter to keep it
        lay.addWidget(self.name)
        lay.addWidget(hint("Leave it as it is, or empty, to name it after the first show or film you added."))
        self.error = QLabel("")
        self.error.setObjectName("warn")
        lay.addWidget(self.error)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = button("Done", "primary")
        ok.clicked.connect(self._accept)
        row.addWidget(ok)
        lay.addLayout(row)
        enter_presses(self, ok)
        self.name.setFocus()

    def result_name(self) -> str:
        return self.name.text().strip() or self.suggestion

    def _accept(self):
        name = self.result_name()
        other = model.find(self.channels, name)
        if other is not None and other is not self.ch:
            self.error.setText(f'There is already a channel called "{name}". Pick another name.')
            return
        self.accept()


# ------------------------------------------------------------------ library scan


class ScanDialog(QDialog):
    def __init__(self, parent=None, movies: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Scanning library")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.addWidget(h2("Reading your movie library" if movies else "Reading your TV library"))
        self.label = hint("Looking for movies..." if movies else "Looking for shows...")
        lay.addWidget(self.label)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        lay.addWidget(self.bar)
        lay.addWidget(hint("Reads each show's .nfo files. Only needed when you add shows to your library."))
        self.shows: list = []
        self.worker = ScanWorker(movies)
        self.worker.progress.connect(self._progress)
        self.worker.finished_ok.connect(self._done)
        self.worker.failed.connect(self._failed)
        QTimer.singleShot(0, self.worker.start)

    def _progress(self, i, n, name):
        self.bar.setRange(0, max(1, n))
        self.bar.setValue(i)
        if name:
            self.label.setText(f"{i + 1} / {n}   {name}")

    def _done(self, shows):
        self.shows = shows
        self.accept()

    def _failed(self, err):
        QMessageBox.warning(self, "Scan failed", err)
        self.reject()

    def closeEvent(self, ev):
        if self.worker.isRunning():
            ev.ignore()
        else:
            super().closeEvent(ev)


def ensure_library(parent) -> list[library.LibShow] | None:
    """Make sure there is a library folder and a scan of it; returns the shows."""
    if not library.folders():
        QMessageBox.information(parent, "Where are your TV shows?",
                                "Pick the folder that holds your show folders "
                                "(for example  …/Media/TV shows).")
        d = choose_folder(parent, "Choose your TV shows folder")
        if not d:
            return None
        library.set_folders([d])
    shows = library.cached()
    if shows is None or library.has_new_folders():       # new show folders since the last scan
        dlg = ScanDialog(parent)
        if dlg.exec() != QDialog.Accepted:
            return None
        shows = dlg.shows
    return shows


def movies_report(parent, found: int, new: int) -> None:
    """After a movie rescan: how many, where it looked, and what it left out and why."""
    from .. import media_index

    folders = library.movie_folders()
    every = library.movies_left_out()
    left = [x for x in every if x[1] not in media_index.EXTRA_REASONS]
    extras = len(every) - len(left)
    text = (f"Found {found} movies" + (f", {new} of them new (added to the top of the list)." if new else ", nothing new.")
            + "\n\nLooked in:\n" + "\n".join("   " + f for f in folders))
    box = QMessageBox(QMessageBox.Information if not left else QMessageBox.Warning, "Movies rescanned", text,
                      parent=parent)
    if left:
        reasons: dict[str, int] = {}
        for _path, why in left:
            reasons[why] = reasons.get(why, 0) + 1
        box.setInformativeText("Left out:\n" + "\n".join(f"• {n} × {why}" for why, n in reasons.items())
                               + "\n\nShow Details… lists them.")
        box.setDetailedText("\n".join(f"{path}\n    {why}" for path, why in left))
    elif not new:
        box.setInformativeText("New films not showing up? Check they're inside one of these folders "
                               f"({paths.in_settings('Libraries → Movie library folders')}).")
    if extras:
        box.setInformativeText((box.informativeText() + "\n\n" if box.informativeText() else "")
                               + f"({extras} trailers and extras skipped, as they should be.)")
    box.exec()


def ensure_movie_library(parent) -> list[library.LibMovie] | None:
    if not library.movie_folders():
        QMessageBox.information(parent, "Where are your movies?",
                                "Pick the folder that holds your movies (for example  …/Media/Movies).")
        d = choose_folder(parent, "Choose your movies folder")
        if not d:
            return None
        library.set_movie_folders([d])
    movies = library.cached_movies()
    if movies is None:
        dlg = ScanDialog(parent, movies=True)
        if dlg.exec() != QDialog.Accepted:
            return None
        movies = dlg.shows
    return movies


class MoviePicker(QDialog):
    """Pick movies by hand, or filter by genre / decade and tick everything shown."""

    def __init__(self, movies: list[library.LibMovie], already: set[str], parent=None, editable: bool = False):
        """editable: films already on the channel can be unticked (selected() is then the full list)."""
        super().__init__(parent)
        self.editable = editable
        self.setWindowTitle("Choose films" if editable else "Add movies")
        self.resize(760, 720)
        self.extra: dict[str, library.LibMovie] = {}
        lay = QVBoxLayout(self)
        lay.addWidget(theme.ChromeLabel("ADD MOVIES", 24))
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search titles…")
        row.addWidget(self.search, 1)
        self.genre = QComboBox()
        self.genre.addItem("All genres", None)
        for g in sorted({g for m in movies for g in m.genres}):
            self.genre.addItem(g, g)
        row.addWidget(self.genre)
        self.decade = QComboBox()
        self.decade.addItem("All years", None)
        for d in sorted({(m.year // 10) * 10 for m in movies if m.year}):
            self.decade.addItem(f"{d}s", d)
        row.addWidget(self.decade)
        self.used = usage_filter()
        self.used.currentIndexChanged.connect(self._filter)
        row.addWidget(self.used)
        self.rated = rating_filter()
        self.rated.currentIndexChanged.connect(self._filter)
        row.addWidget(self.rated)
        lay.addLayout(row)
        self.usage = library_usage()[1]
        self.list = QListWidget()
        self.list.setIconSize(QSize(*BADGE_SIZE))
        for m in movies:
            self._add_item(m, m.path in already)
        self.list.itemClicked.connect(self._toggle)
        self.list.itemChanged.connect(lambda _it: self._count())
        lay.addWidget(self.list, 1)
        self.count = hint("")
        lay.addWidget(self.count)
        for w_ in (self.search,):
            w_.textChanged.connect(self._filter)
        self.genre.currentIndexChanged.connect(self._filter)
        self.decade.currentIndexChanged.connect(self._filter)

        row = QHBoxLayout()
        all_btn = button("Tick all shown")
        all_btn.setToolTip("Tick every movie matching the search and filters, e.g. all 1980s Sci-Fi")
        all_btn.clicked.connect(lambda: self._set_shown(True))
        none_btn = button("Untick shown")
        none_btn.clicked.connect(lambda: self._set_shown(False))
        rescan = button("Rescan")
        rescan.clicked.connect(self._rescan)
        browse = button("Add any folder…")
        browse.setToolTip("Every video in a folder becomes a movie. No NFO files needed.")
        browse.clicked.connect(self._browse)
        for b in (all_btn, none_btn, rescan, browse):
            row.addWidget(b)
        row.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        ok = button("Done" if editable else "Add selected", "primary")
        ok.clicked.connect(self.accept)
        self._ok = ok
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        self._count()
        enter_presses(self, self._ok)

    def _add_item(self, m: library.LibMovie, on_channel: bool = False, checked: bool = False, top: bool = False):
        bits = [m.label]
        if m.genres:
            bits.append(" / ".join(m.genres[:3]))
        if m.length_text:
            bits.append(m.length_text)
        it = QListWidgetItem("      ".join(bits) + ("   (on this channel)" if on_channel and not self.editable else ""))
        it.setData(Qt.UserRole, m.path)
        it.setData(Qt.UserRole + 1, (m.title.lower(), set(m.genres), m.year))
        mark_usage(it, self.usage.get(m.path), m.rating)
        if on_channel and self.editable:
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
        elif on_channel:
            it.setFlags(Qt.ItemIsEnabled)
            it.setCheckState(Qt.Checked)
        else:
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        if top:
            self.list.insertItem(0, it)
        else:
            self.list.addItem(it)

    def _toggle(self, it: QListWidgetItem):
        if it.flags() & Qt.ItemIsUserCheckable:
            it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def _filter(self, *_):
        t = self.search.text().lower().strip()
        g, d = self.genre.currentData(), self.decade.currentData()
        for i in range(self.list.count()):
            it = self.list.item(i)
            title, genres, year = it.data(Qt.UserRole + 1)
            ok = (not t or t in title) and (g is None or g in genres) and \
                (d is None or (year is not None and d <= year < d + 10)) and usage_ok(it, self.used.currentData()) \
                and rating_ok(it, self.rated.currentData())
            it.setHidden(not ok)

    def _set_shown(self, on: bool):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if not it.isHidden() and it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _count(self):
        n = len(self.selected())
        self.count.setText(f"{n} selected" if n else "Tick movies, or filter by genre/decade and use “Tick all shown”.")

    def _rescan(self):
        dlg = ScanDialog(self, movies=True)
        if dlg.exec() != QDialog.Accepted:
            return
        listed = {self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())}
        new = [m for m in dlg.shows if m.path not in listed]
        for m in reversed(new):                    # straight into this list, at the top
            self._add_item(m, top=True)
        self._filter()
        self._count()
        movies_report(self, len(dlg.shows), len(new))

    def _browse(self):
        from .. import media_index

        d = choose_folder(self, "Choose a folder of videos")
        if not d:
            return
        for mv in reversed(media_index.scan_movies(Path(d))):
            lm = library.movie_from_scan(mv)
            self.extra[lm.path] = lm
            self._add_item(lm, checked=True, top=True)
        self._count()

    def selected(self) -> list[str]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).flags() & Qt.ItemIsUserCheckable and self.list.item(i).checkState() == Qt.Checked]


# ------------------------------------------------------------------ show picker


class ShowPicker(QDialog):
    """Pick shows by hand, or filter by genre and tick everything shown."""

    def __init__(self, shows: list[library.LibShow], already: set[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add shows")
        self.resize(760, 720)
        self.all_shows = shows
        self.already = already
        lay = QVBoxLayout(self)
        lay.addWidget(theme.ChromeLabel("ADD SHOWS", 24))
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search shows…")
        self.search.textChanged.connect(self._filter)
        row.addWidget(self.search, 1)
        self.genre = QComboBox()
        self.genre.addItem("All genres", None)
        for g in sorted({g for sh in shows for g in sh.genres}):
            self.genre.addItem(g, g)
        self.genre.currentIndexChanged.connect(self._filter)
        if self.genre.count() == 1:
            self.genre.setToolTip("No genres yet - press Rescan to read them from your tvshow.nfo files")
        row.addWidget(self.genre)
        self.used = usage_filter()
        self.used.currentIndexChanged.connect(self._filter)
        row.addWidget(self.used)
        self.rated = rating_filter()
        self.rated.currentIndexChanged.connect(self._filter)
        row.addWidget(self.rated)
        lay.addLayout(row)
        self.usage = library_usage()[0]
        self.list = QListWidget()
        self.list.setIconSize(QSize(*BADGE_SIZE))
        self._fill(shows)
        self.list.itemClicked.connect(self._toggle)
        self.list.itemChanged.connect(lambda _it: self._count())
        lay.addWidget(self.list, 1)
        self.count = hint("")
        lay.addWidget(self.count)
        self.skipped_note = hint("")
        self.skipped_note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.skipped_note)
        self._show_skipped()
        lay.addWidget(hint("Not in the list? “Add any folder…” takes any folder of videos: home movies, "
                           "old tapes, a folder of commercials, or a whole folder of shows. No NFO files needed."))

        row = QHBoxLayout()
        all_btn = button("Tick all shown")
        all_btn.setToolTip("Tick every show matching the search and genre, e.g. all Animation")
        all_btn.clicked.connect(lambda: self._set_shown(True))
        none_btn = button("Untick shown")
        none_btn.clicked.connect(lambda: self._set_shown(False))
        rescan = button("Rescan")
        rescan.setToolTip("Look for new shows and episodes in your library folders")
        rescan.clicked.connect(self._rescan)
        browse = button("Add any folder…")
        browse.setToolTip("Any folder of videos works, no NFO files needed. Files play in name order "
                          "(or by S01E02 numbers if the names have them).")
        browse.clicked.connect(self._browse)
        for b_ in (all_btn, none_btn, rescan, browse):
            row.addWidget(b_)
        row.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        ok = button("Add selected", "primary")
        ok.clicked.connect(self.accept)
        self._ok = ok
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        self._count()
        self.search.setFocus()
        enter_presses(self, self._ok)

    def _add_item(self, folder: str, title: str, detail: str, genres: list[str], on_channel=False,
                  checked=False, top=False, rating: str = ""):
        bits = [title, detail] + ([" / ".join(genres[:3])] if genres else [])
        it = QListWidgetItem("      ".join(bits) + ("   (on this channel)" if on_channel else ""))
        it.setData(Qt.UserRole, folder)
        it.setData(Qt.UserRole + 1, (title.lower(), set(genres)))
        mark_usage(it, self.usage.get(folder), rating)
        if on_channel:
            it.setFlags(Qt.ItemIsEnabled)
            it.setCheckState(Qt.Checked)
        else:
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        if top:
            self.list.insertItem(0, it)
        else:
            self.list.addItem(it)

    def _toggle(self, it: QListWidgetItem):
        if it.flags() & Qt.ItemIsUserCheckable:
            it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def _filter(self, *_):
        t = self.search.text().lower().strip()
        g = self.genre.currentData()
        for i in range(self.list.count()):
            it = self.list.item(i)
            title, genres = it.data(Qt.UserRole + 1)
            it.setHidden(not ((not t or t in title) and (g is None or g in genres)
                              and usage_ok(it, self.used.currentData())
                              and rating_ok(it, self.rated.currentData())))

    def _set_shown(self, on: bool):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if not it.isHidden() and it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _count(self):
        n = len(self.selected())
        self.count.setText(f"{n} selected" if n else "Tick shows, or filter by genre and use “Tick all shown”.")

    def _fill(self, shows: list[library.LibShow], ticked: set[str] = frozenset()) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for sh in shows:
            self._add_item(sh.folder, sh.title, f"{sh.episodes} episodes · season {sh.season_text}",
                           sh.genres, on_channel=sh.folder in self.already, checked=sh.folder in ticked,
                           rating=sh.rating)
        self.list.blockSignals(False)

    def _show_skipped(self) -> None:
        """Folders in the library that aren't listed, and why (so nothing just silently goes missing)."""
        sk = library.skipped()
        if not sk:
            self.skipped_note.setText("")
            return
        shown = "; ".join(f"{Path(s['folder']).name} ({s['why']})" for s in sk[:6])
        more = f"; and {len(sk) - 6} more" if len(sk) > 6 else ""
        self.skipped_note.setText(f"Not listed: {shown}{more}.")

    def _rescan(self):
        dlg = ScanDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        before = len(self.all_shows)
        ticked = set(self.selected())                     # keep what's ticked
        self.all_shows = dlg.shows
        self._fill(self.all_shows, ticked)
        known = {self.genre.itemData(i) for i in range(self.genre.count())}
        for g in sorted({g for sh in self.all_shows for g in sh.genres} - known):
            self.genre.addItem(g, g)
        self._filter()
        self._count()
        self._show_skipped()
        new = len(self.all_shows) - before
        self.count.setText(self.count.text() + (f"   ·   {new} new show{'s' if new != 1 else ''} found" if new > 0 else
                                                "   ·   no new shows found"))

    def _browse(self):
        from .. import media_index

        d = choose_folder(self, "Choose a show folder (or a folder of shows)")
        if not d:
            return
        shows = media_index.looks_like_library(Path(d))
        if shows:
            r = QMessageBox.question(
                self, "A folder of shows",
                f"“{Path(d).name}” holds {len(shows)} shows.\n\n"
                "Yes: add them as separate shows (ticked, untick any you don't want).\n"
                "No: treat the whole folder as one show.",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes:
                known = {self.list.item(i).data(Qt.UserRole): self.list.item(i) for i in range(self.list.count())}
                for sd in reversed(shows):
                    if str(sd) in known:
                        it = known[str(sd)]
                        if it.flags() & Qt.ItemIsUserCheckable:
                            it.setCheckState(Qt.Checked)
                        continue
                    self._add_item(str(sd), media_index.show_title(sd), "(folder)",
                                   media_index.show_genres(sd), checked=True, top=True,
                                   rating=media_index.show_rating(sd))
                self._count()
                return
        self._add_item(d, Path(d).name, "(folder)", [], checked=True, top=True,
                       rating=media_index.show_rating(Path(d)))
        self._count()

    def selected(self) -> list[str]:
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.flags() & Qt.ItemIsUserCheckable and it.checkState() == Qt.Checked:
                out.append(it.data(Qt.UserRole))
        return out


# ------------------------------------------------------------------ build progress


class BuildDialog(QDialog):
    def __init__(self, channels: list[model.Channel], all_channels: list[model.Channel], parent=None,
                 schedule: str = "current"):
        super().__init__(parent)
        self.setWindowTitle("Building channels" if schedule == "current" else "Building the Future schedule")
        self.resize(640, 220)
        lay = QVBoxLayout(self)
        lay.addWidget(theme.ChromeLabel("BUILDING", 24))
        self.chan = h2("")
        lay.addWidget(self.chan)
        self.stepl = hint("Starting…")
        lay.addWidget(self.stepl)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        lay.addWidget(self.bar)
        self.details_btn = button("Show details", "flat")
        self.details_btn.clicked.connect(self._toggle_details)
        lay.addWidget(self.details_btn, 0, Qt.AlignLeft)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(4000)
        self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.log.hide()
        lay.addWidget(self.log, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_btn = button("Close", "primary")
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        self.failures: list = []
        if schedule == "current":
            self.worker = BuildWorker(channels, all_channels)
        else:                   # another schedule builds in a child process (FS42: one schedule per process)
            from .workers import ScheduleBuildWorker

            self.worker = ScheduleBuildWorker(schedule, [c.name for c in channels])
        self.schedule = schedule
        self.worker.line.connect(self._line)
        self.worker.step.connect(lambda s: self.stepl.setText(s.split("] ", 1)[-1]))
        self.worker.channel_started.connect(self._chan)
        self.worker.done.connect(self._done)
        QTimer.singleShot(0, self.worker.start)

    def _toggle_details(self):
        show = self.log.isHidden()
        self.log.setVisible(show)
        self.details_btn.setText("Hide details" if show else "Show details")
        if show:
            self.resize(self.width(), max(self.height(), 520))

    def _line(self, text: str):
        self.log.appendPlainText(text)

    def _chan(self, i, n, name):
        self.chan.setText(f"CHANNEL {name.upper()}   ({i + 1} OF {n})")

    def _done(self, failures):
        self.failures = failures
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        if failures:
            self.stepl.setText("Some channels could not be built:\n" + "\n".join(f"• {n}: {e}" for n, e in failures))
            self.stepl.setObjectName("warn")
            self.stepl.setStyleSheet(restyle(f"color: {theme.SUN};"))
            if self.log.isHidden():
                self._toggle_details()
        else:
            self.stepl.setText("All done. Your channels are on the air." if self.schedule == "current" else
                               "All done. These channels are ready in the Future schedule; Export puts them "
                               "on the air.")
        self.close_btn.setEnabled(True)

    def closeEvent(self, ev):
        if self.worker.isRunning():
            ev.ignore()
        else:
            super().closeEvent(ev)


# ------------------------------------------------------------------ settings


class SettingsDialog(QDialog):
    _last_tab = 0

    def __init__(self, parent=None, values: dict | None = None, store=None):
        """values / store: the setup window's special-channel panels build a hidden copy of this dialog and show
        one section of it; values are the settings to start from, store(s) saves them (default: settings.json)."""
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        self.s = dict(values) if values is not None else settings.load()
        self._store = store
        from PySide6.QtWidgets import QScrollArea, QTabWidget

        outer = QVBoxLayout(self)
        outer.addWidget(theme.ChromeLabel("SETTINGS", 26))
        # Neon: three tabs (owner, 2 Dec: the one long page had grown too long). XCable keeps its single page in
        # the original order (owner: XCable isn't changed unless asked). Each section is built into its own block
        # here and placed at the end. Only the layout differs: every setting is still saved by _save_settings().
        self.outer = outer
        self._sections: dict[str, QWidget] = {}

        def sec(key: str) -> QVBoxLayout:
            w = QWidget()
            w.setObjectName("settingsBody")
            box = QVBoxLayout(w)
            box.setContentsMargins(0, 0, 0, 0)
            self._sections[key] = w
            return box

        # ---- Main: updates first, then how TV mode starts and sounds, then the channels
        from .. import updater

        lay = sec("updates")
        lay.addWidget(h2("Updates"))
        row = QHBoxLayout()
        self.update_label = QLabel(f"Version {updater.version()}" if updater.available()
                                   else f"This copy of {paths.APP_NAME} can't update itself.")
        self.update_label.setObjectName("dim")
        self.update_label.setWordWrap(True)
        row.addWidget(self.update_label, 1)
        self.update_btn = button("Check for updates")
        self.update_btn.setEnabled(updater.available())
        self.update_btn.clicked.connect(self._check_updates)
        row.addWidget(self.update_btn)
        lay.addLayout(row)
        lay.addWidget(hint(f"Downloads the newest {paths.APP_NAME} and restarts. Your channels, settings and media are kept."))

        lay = sec("start")
        lay.addWidget(h2("Starting up"))
        self.launch_tv = QCheckBox("Launch straight into TV mode (skip this setup window)")
        self.launch_tv.setChecked(bool(self.s.get("launch_into_tv")))
        lay.addWidget(self.launch_tv)
        lay.addWidget(hint(f"You can always reach setup again with:  {paths.launch_hint()} setup"))
        self.remember = QCheckBox("Start on the last channel watched")
        self.remember.setChecked(bool(self.s.get("remember_last_channel", True)))
        lay.addWidget(self.remember)
        row = QHBoxLayout()
        self.keep_awake = QCheckBox("Keep the computer awake while watching TV")
        self.keep_awake.setChecked(bool(self.s.get("keep_awake", True)))
        row.addWidget(self.keep_awake)
        row.addWidget(QLabel("until no button is pressed for"))
        self.awake_hours = QComboBox()
        for hrs, label in ((1, "1 hour"), (2, "2 hours"), (3, "3 hours"), (4, "4 hours"), (6, "6 hours"),
                           (8, "8 hours"), (0, "ever (never sleep)")):
            self.awake_hours.addItem(label, hrs)
        self.awake_hours.setCurrentIndex(max(0, self.awake_hours.findData(int(self.s.get("keep_awake_hours", 4)))))
        self.keep_awake.toggled.connect(self.awake_hours.setEnabled)
        self.awake_hours.setEnabled(self.keep_awake.isChecked())
        row.addWidget(self.awake_hours)
        row.addStretch(1)
        lay.addLayout(row)

        lay = sec("look")
        self._look_ui(lay)

        lay = sec("picture")
        lay.addWidget(h2("Picture & sound"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Video decoding"))
        self.hwdec = QComboBox()
        self.hwdec.addItem("Software (safest)", "no")
        self.hwdec.addItem("Graphics card (less CPU, try it on AMD/Intel)", "auto-safe")
        self.hwdec.setCurrentIndex(0 if self.s.get("hwdec", "no") == "no" else 1)
        row.addWidget(self.hwdec, 1)
        lay.addLayout(row)
        self.volume = self._slider(lay, "TV volume", int(self.s.get("volume", 100)), 130)
        self.ad_volume = self._slider(lay, "Commercials (% of TV)", int(self.s.get("ad_volume", 50)), 100)
        self.hiss = self._slider(lay, "Static hiss volume", int(self.s.get("hiss_volume", 35)), 100)

        lay = sec("make_room")
        self._make_room_ui(lay)
        lay = sec("guide")
        lay.addWidget(h2("TV guide channel"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Guide on channel"))
        self.guide = QSpinBox()
        self.guide.setRange(0, 999)
        self.guide.setSpecialValueText("off")
        self.guide.setValue(int(self.s.get("guide_channel", 5) or 0))
        self.guide.setFixedWidth(110)
        row.addWidget(self.guide)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("Lists what's on every channel. Set to 0 to turn it off."))
        row = QHBoxLayout()
        row.addWidget(QLabel("Guide music"))
        self.gmusic = QComboBox()
        from .. import assets_gen

        for key, name in assets_gen.music_options():
            self.gmusic.addItem(name, key)
        cur = {"fantasy": "crystal"}.get(self.s.get("guide_music", "shuffle"), self.s.get("guide_music", "shuffle"))
        self.gmusic.setCurrentIndex(max(0, self.gmusic.findData(cur)))
        row.addWidget(self.gmusic, 1)
        lay.addLayout(row)
        lay.addWidget(hint("Ten original RPG-style synth & metal tracks; also changeable with MENU on the guide. "
                           "Or drop your own guide_music.mp3 in ~/.local/share/getsome/overrides/"))
        row = QHBoxLayout()
        self.gpreview = QCheckBox("Preview window on the guide, showing")
        self.gpreview.setChecked(bool(self.s.get("guide_preview", True)))
        row.addWidget(self.gpreview)
        self.gpreview_step = QComboBox()
        for n, label in ((1, "every channel"), (2, "every 2nd channel"), (3, "every 3rd channel"),
                         (5, "every 5th channel")):
            self.gpreview_step.addItem(label, n)
        self.gpreview_step.setCurrentIndex(max(0, self.gpreview_step.findData(int(self.s.get("guide_preview_step", 1)))))
        row.addWidget(self.gpreview_step)
        row.addWidget(QLabel("for"))
        self.gpreview_secs = QSpinBox()
        self.gpreview_secs.setRange(3, 60)
        self.gpreview_secs.setSuffix(" s each")
        self.gpreview_secs.setValue(int(self.s.get("guide_preview_seconds", 8)))
        row.addWidget(self.gpreview_secs)
        row.addStretch(1)
        self.gpreview.toggled.connect(self.gpreview_step.setEnabled)
        self.gpreview.toggled.connect(self.gpreview_secs.setEnabled)
        self.gpreview_step.setEnabled(self.gpreview.isChecked())
        self.gpreview_secs.setEnabled(self.gpreview.isChecked())
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Guide sound"))
        self.gaudio = QComboBox()
        self.gaudio.addItem("Guide music", "music")
        self.gaudio.addItem("The preview channel's sound", "preview")
        self.gaudio.setCurrentIndex(max(0, self.gaudio.findData(self.s.get("guide_audio", "music"))))
        row.addWidget(self.gaudio, 1)
        self.gpreview.toggled.connect(self.gaudio.setEnabled)
        self.gaudio.setEnabled(self.gpreview.isChecked())
        lay.addLayout(row)
        lay.addWidget(hint("Also switchable with MENU while you're on the guide."))

        lay = sec("ondemand")
        lay.addWidget(h2("On Demand"))
        row = QHBoxLayout()
        row.addWidget(QLabel("On Demand channel"))
        self.ondemand = QSpinBox()
        self.ondemand.setRange(0, 999)
        self.ondemand.setSpecialValueText("none")
        self.ondemand.setValue(int(self.s.get("ondemand_channel", 4) or 0))
        self.ondemand.setFixedWidth(110)
        row.addWidget(self.ondemand)
        row.addStretch(1)
        clear = button("Clear viewing history…")
        clear.clicked.connect(self._clear_ondemand)
        row.addWidget(clear)
        lay.addLayout(row)
        taken = next((c for c in model.load() if c.number == self.ondemand.value()), None)
        lay.addWidget(hint(
            "Every show and film in your library folders, to watch whenever you like, with their artwork. "
            "In TV mode press BACK → “Switch to On Demand”, or tune to this channel (clips of what's new and "
            "what you were watching; OK opens On Demand). 0 = no channel, still in the BACK menu."
            + (f" Channel {taken.number} is “{taken.name}” at the moment, so it keeps that number."
               if taken else "")))
        self.od_after = self._slider(lay, "Preview after", int(self.s.get("ondemand_preview_after", 3)), 30,
                                     fmt=lambda v: f"{v} s resting on a title" if v else "Off (no previews)")
        self.od_for = self._slider(lay, "Then play it after", int(self.s.get("ondemand_preview_for", 15)), 60,
                                   fmt=lambda v: f"{v} s of preview" if v else "Never (press OK)")
        self.od_music = self._slider(lay, "Browsing music", int(self.s.get("ondemand_music_volume", 14)), 60,
                                     fmt=lambda v: f"{v}% of TV volume" if v else "Off")
        self.od_pvol = self._slider(lay, "Preview sound", int(self.s.get("ondemand_preview_volume", 70)), 100,
                                    fmt=lambda v: f"{v}% of TV volume" if v else "Silent")
        lay.addWidget(hint("Previews play in the big picture at the top of On Demand when you rest on a title, "
                           "then carry on full screen as the real thing. Changes apply the next time TV mode "
                           "starts."))
        row = QHBoxLayout()
        sort_b = button("Sort titles…")
        sort_b.clicked.connect(self._sort_titles)
        row.addWidget(sort_b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("Movies and TV shows have rows for finer genres (Treasure hunts, Martial arts, Food and "
                           "cooking…), made from each title's genres, tags and plot. “Sort titles…” moves a title "
                           "into other rows by hand; your files aren't changed."))
        self.od_fetch = QCheckBox("Show “Fetch from the internet” on actor pages")
        self.od_fetch.setChecked(bool(self.s.get("ondemand_actor_fetch", True)))
        lay.addWidget(self.od_fetch)
        row = QHBoxLayout()
        forget_b = button("Forget fetched actor info…")
        forget_b.clicked.connect(self._forget_actors)
        row.addWidget(forget_b)
        log_b = button("Show the lookup log…")
        log_b.clicked.connect(self._actor_log)
        row.addWidget(log_b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("Actor photos and details come from your info files and .actors folders first. For "
                           "someone with nothing saved, the actor's page can offer a button to look them up. "
                           "It always asks first and names the sites, never runs by itself, and every lookup is "
                           "logged. Untick this to hide the button everywhere (on cable boxes too)."))

        # VacuumTube, RetroDECK, Steam and the live channels: one section each (the setup window's channel list
        # shows each on its own), still together on the Main tab here
        for key, ui in (("vacuumtube", self._vacuumtube_ui), ("retrodeck", self._retrodeck_ui),
                        ("steam", self._steam_ui), ("news", self._news_ui)):
            lay = sec(key)
            if not paths.XCABLE:
                ui(lay)

        lay = sec("ads")
        lay.addWidget(h2("Commercial breaks"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Fake product ads"))
        self.products = QComboBox()
        for key, label in (("few", "A few (mostly show promos, trivia and lineups)"),
                           ("lots", "Lots (all 14 products)"), ("none", "None (only show cards)")):
            self.products.addItem(label, key)
        self.products.setCurrentIndex(max(0, self.products.findData(self.s.get("ads_products", "few"))))
        row.addWidget(self.products, 1)
        lay.addLayout(row)
        lay.addWidget(hint("For channels with “Commercial breaks” ticked. Rebuild after changing this (" + ("Maintenance → Rebuild all channels, below" if paths.XCABLE else "“Rebuild all channels…” under the channel list") + ")."))

        lay = sec("restricted")
        lay.addWidget(h2("Restricted channels"))
        row = QHBoxLayout()
        row.addWidget(QLabel("PIN"))
        self.pin = QLineEdit(str(self.s.get("restricted_pin") or "69"))
        from PySide6.QtGui import QRegularExpressionValidator
        from PySide6.QtCore import QRegularExpression

        self.pin.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{1,12}"), self.pin))
        self.pin.setMaxLength(12)
        self.pin.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.pin.setMaximumWidth(160)
        row.addWidget(self.pin)
        row.addSpacing(20)
        row.addWidget(QLabel("Lock again after"))
        self.relock = QComboBox()
        for m, label in ((30, "30 minutes"), (60, "1 hour"), (120, "2 hours"), (180, "3 hours"),
                         (240, "4 hours"), (0, "never (until TV mode closes)")):
            self.relock.addItem(label, m)
        self.relock.setCurrentIndex(max(0, self.relock.findData(int(self.s.get("relock_minutes", 120)))))
        row.addWidget(self.relock)
        row.addWidget(QLabel("away from them"))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("Channels ticked “Restricted” are blurred and silent in TV mode until this PIN is "
                           "typed on the remote (press OK on the channel). Watching a restricted channel keeps them open; they lock again quietly after the time above spent on "
                           "other channels, and always when TV mode closes."))

        # ---- Libraries: where the shows, films, music, audiobooks and commercials are
        lay = sec("tv")
        lay.addWidget(h2("TV library folders"))
        self.folders = QListWidget()
        self.folders.addItems(self.s.get("library_folders", []))
        self.folders.setMaximumHeight(110)
        self.folders.setTextElideMode(Qt.ElideMiddle)
        self.folders.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.folders)
        row = QHBoxLayout()
        add = button("Add folder…")
        add.clicked.connect(self._add_folder)
        rm = button("Remove")
        rm.clicked.connect(lambda: [self.folders.takeItem(self.folders.row(i)) for i in self.folders.selectedItems()])
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("Folders that contain your show folders, e.g. “…/Media/TV shows”."))
        row = QHBoxLayout()
        nfo_b = button("Episode info maker…")
        nfo_b.clicked.connect(self._nfo_maker)
        row.addWidget(nfo_b)
        nfo_log = button("Show the lookup log…")
        nfo_log.clicked.connect(self._nfo_log)
        row.addWidget(nfo_log)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("Writes the info files (.nfo) for a show numbered straight through, like anime ripped as "
                           "1 to 170, when TinyMediaManager's seasons don't fit. You check every episode before "
                           "anything is written, your videos are never renamed, and a write can be undone."))
        self.nfo_lookup = QCheckBox("Let the episode info maker look up episode lists on the internet")
        self.nfo_lookup.setChecked(bool(self.s.get("nfo_lookup", True)))
        lay.addWidget(self.nfo_lookup)
        lay.addWidget(hint("It always asks first and names the site, never runs by itself, and every lookup is "
                           "logged. Untick to hide the lookup (applies after Save)."))
        self.auto_mount_libs = QCheckBox("Open the drives my library folders are on when this computer starts")
        self.auto_mount_libs.setChecked(bool(self.s.get("auto_mount_libraries")))
        lay.addWidget(self.auto_mount_libs)
        lay.addWidget(hint(f"For a USB or external drive that otherwise stays closed until you open it in the file "
                           f"manager. Covers the TV, movie, music, audiobook and commercial folders. "
                           f"{paths.APP_NAME} learns a drive while it's open, so open it once after adding a "
                           f"folder on it; from then on it's opened at start (including the home-network "
                           f"sharing that starts by itself)."))

        lay = sec("movies")
        lay.addWidget(h2("Movie library folders"))
        self.mfolders = QListWidget()
        self.mfolders.addItems(self.s.get("movie_folders", []))
        self.mfolders.setMaximumHeight(80)
        self.mfolders.setTextElideMode(Qt.ElideMiddle)
        self.mfolders.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.mfolders)
        row = QHBoxLayout()
        addm = button("Add folder…")
        addm.clicked.connect(lambda: self._add_to(self.mfolders, "Choose a movies folder"))
        rmm = button("Remove")
        rmm.clicked.connect(lambda: [self.mfolders.takeItem(self.mfolders.row(i)) for i in self.mfolders.selectedItems()])
        row.addWidget(addm)
        row.addWidget(rmm)
        row.addStretch(1)
        lay.addLayout(row)

        lay = sec("music")
        self._music_ui(lay)
        lay = sec("books")
        self._books_ui(lay)
        lay = sec("commercials")
        lay.addWidget(h2("Commercial folders"))
        self.cfolders = QListWidget()
        self.cfolders.addItems(self.s.get("commercial_folders", []))
        self.cfolders.setMaximumHeight(80)
        self.cfolders.setTextElideMode(Qt.ElideMiddle)
        self.cfolders.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.cfolders)
        row = QHBoxLayout()
        addc = button("Add folder…")
        addc.clicked.connect(lambda: self._add_to(self.cfolders, "Choose a folder of commercials"))
        rmc = button("Remove")
        rmc.clicked.connect(lambda: [self.cfolders.takeItem(self.cfolders.row(i)) for i in self.cfolders.selectedItems()])
        row.addWidget(addc)
        row.addWidget(rmc)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hint("Your own commercials (old TV ads, station idents, trailers…), subfolders included. They play "
                           "on every channel with “Commercial breaks” ticked. After changing these, press "
                           "“Build all changed”."))

        # ---- System & fixes: shortcuts and Steam, the remote, the home network, maintenance
        lay = sec("shortcuts")
        lay.addWidget(h2("Shortcuts"))
        row = QHBoxLayout()
        self.menu_label = QLabel("")
        self.menu_label.setObjectName("dim")
        self.menu_label.setWordWrap(True)
        row.addWidget(self.menu_label, 1)
        self.menu_btn = button("")
        self.menu_btn.clicked.connect(self._toggle_menu)
        row.addWidget(self.menu_btn)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.desk_label = QLabel("")
        self.desk_label.setObjectName("dim")
        self.desk_label.setWordWrap(True)
        row.addWidget(self.desk_label, 1)
        self.desk_btn = button("")
        self.desk_btn.clicked.connect(self._toggle_desktop)
        row.addWidget(self.desk_btn)
        lay.addLayout(row)
        row = QHBoxLayout()
        steam_label = QLabel(f"Steam: adds {paths.APP_NAME} to your Steam library with its own artwork, starting "
                             "straight in TV mode (great for Big Picture). Close Steam first.")
        steam_label.setObjectName("dim")
        steam_label.setWordWrap(True)
        row.addWidget(steam_label, 1)
        steam_btn = button("Add to Steam")
        steam_btn.clicked.connect(self._add_to_steam)
        row.addWidget(steam_btn)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("When Steam starts it"))
        self.steam_window = QComboBox()
        self.steam_window.addItem("Normal window (every remote button works)", "wayland")
        self.steam_window.addItem("Compatibility window (only if Big Picture shows no picture)", "x11")
        self.steam_window.setCurrentIndex(max(0, self.steam_window.findData(self.s.get("steam_window", "wayland"))))
        self.steam_window.setToolTip("The compatibility window can't receive some remote buttons, such as OK.\n"
                                     "Use Enter on a keyboard instead if you need it.")
        row.addWidget(self.steam_window, 1)
        lay.addLayout(row)
        if not paths.XCABLE:                    # channel 97 is Neon Cable 42 only
            from .steam_dialogs import add_steam_fix_section

            add_steam_fix_section(self, lay)
        self._menu_ui()

        # the head-end / cable box: its own tab (owner, 31 Dec), with each box's or the head-end's live status
        lay = sec("network")
        from .headend_tab import add_headend_section
        from .network_dialogs import add_remote_section

        if paths.XCABLE:
            lay.addWidget(h2("Head-end / cable box"))
        add_headend_section(self, lay)
        lay = sec("remote")
        add_remote_section(self, lay)

        lay = sec("maintenance")
        if hasattr(parent, "cleanup"):
            lay.addWidget(h2("Maintenance"))
            row = QHBoxLayout()
            row.addWidget(QLabel("Broken, leftover, empty or duplicate channels"), 1)
            tidy = button("Clean up channels…")
            tidy.clicked.connect(parent.cleanup)
            row.addWidget(tidy)
            lay.addLayout(row)
            if paths.XCABLE:               # Neon Cable 42: these three are under the channel list (31 Dec tidy-up)
                row = QHBoxLayout()
                row.addWidget(QLabel("Rebuild every channel (after an update or a commercials change)"), 1)
                rb = button("Rebuild all channels…")
                rb.clicked.connect(lambda: (self._save_settings(), parent.rebuild_all()))
                row.addWidget(rb)
                lay.addLayout(row)
                row = QHBoxLayout()
                row.addWidget(QLabel("Changed or replaced video files? Re-read them and fix their channels"), 1)
                rc = button("Recheck files…")
                rc.clicked.connect(lambda: (self._save_settings(), self.accept(), parent.recheck_files()))
                row.addWidget(rc)
                lay.addLayout(row)
                row = QHBoxLayout()
                row.addWidget(QLabel("Delete some or all channels (your media and settings are kept)"), 1)
                ra = button("Mark for deletion…", "danger")
                ra.clicked.connect(lambda: (self._save_settings(), self.accept(), parent.delete_channels()))
                row.addWidget(ra)
                lay.addLayout(row)
            else:
                lay.addWidget(hint("Rebuild all channels, Recheck files and Mark for deletion are under the channel "
                                   "list in the setup window."))

        # Neon Cable 42: the built-in channels' settings live in the setup window's channel list (their own rows
        # since 21 Dec), so Settings no longer repeats them (owner, 31 Dec: "clean up redundancies")
        lay = sec("builtins")
        lay.addWidget(h2("Built-in channels"))
        lay.addWidget(hint("The TV guide, On Demand, Music, Audiobooks, VacuumTube, Steam, RetroDECK and the live "
                           "channels each have their own row in the setup window's channel list (cyan numbers). "
                           "Pick one there to change its number and settings."))

        self._pages: list[QWidget] = []

        def page(keys: list[str]) -> QScrollArea:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setObjectName("settingsScroll")
            scroll.setStyleSheet("QScrollArea#settingsScroll, QWidget#settingsBody { background: transparent; }")
            scroll.viewport().setAutoFillBackground(False)
            body = QWidget()
            body.setObjectName("settingsBody")
            box = QVBoxLayout(body)
            box.setContentsMargins(4, 8, 12, 0)
            for k in keys:
                box.addWidget(self._sections[k])
            box.addStretch(1)
            scroll.setWidget(body)
            self._pages.append(body)
            return scroll

        self.tabs = None
        if paths.XCABLE:                        # the original single page, in its original order
            outer.addWidget(page(["shortcuts", "tv", "movies", "commercials", "start", "guide", "ondemand", "music",
                                  "books", "make_room", "vacuumtube", "retrodeck", "steam", "news", "ads",
                                  "restricted", "picture", "network", "remote",
                                  "updates", "maintenance"]), 1)
        else:
            self.tabs = QTabWidget()
            self.tabs.setObjectName("settingsTabs")
            # the guide, On Demand, VacuumTube, RetroDECK, Steam and news sections are built (the channel list's
            # rows show them, and Save still saves them) but no longer placed here: see "builtins"
            self.tabs.addTab(page(["updates", "start", "look", "picture", "make_room", "builtins", "ads",
                                   "restricted"]),
                             "Main")
            self.tabs.addTab(page(["tv", "movies", "music", "books", "commercials"]), "Libraries")
            self.tabs.addTab(page(["network"]), "Head-end / Cable box")
            self.tabs.addTab(page(["shortcuts", "remote", "maintenance"]), "System && fixes")
            outer.addWidget(self.tabs, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        ok = button("Save", "primary")
        ok.clicked.connect(self._save)
        row.addWidget(cancel)
        row.addWidget(ok)
        outer.addLayout(row)
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry().height() if screen else 900
        tallest = max(b.sizeHint().height() for b in self._pages)
        widest = max(b.sizeHint().width() for b in self._pages)
        self.resize(max(680, widest + 60), min(tallest + 190, int(avail * 0.9)))
        if self.tabs is not None:               # open on the tab used last time (while the setup window is open)
            self.tabs.setCurrentIndex(SettingsDialog._last_tab)
            self.tabs.currentChanged.connect(lambda i: setattr(SettingsDialog, "_last_tab", i))

    # ---------------------------------------------------------------- look (themes)
    def _look_ui(self, lay) -> None:
        """Settings → Main → Look: the theme (brand.THEMES). Neon Cable 42 only; XCable keeps its own look."""
        from .. import brand

        self.theme_pick = None
        if not brand.pickable():
            return
        lay.addWidget(h2("Look"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Theme"))
        self.theme_pick = QComboBox()
        for tid in brand.ORDER:
            self.theme_pick.addItem(brand.THEMES[tid].name, tid)
        cur = self.s.get("theme") if self.s.get("theme") in brand.THEMES else brand.DEFAULT
        self.theme_pick.setCurrentIndex(max(0, self.theme_pick.findData(cur)))
        row.addWidget(self.theme_pick, 1)
        self.theme_swatch = QLabel()
        row.addWidget(self.theme_swatch)
        lay.addLayout(row)
        self.theme_blurb = hint("")
        lay.addWidget(self.theme_blurb)
        lay.addWidget(hint("Colours, letters and backdrops of TV mode and this window. Your channels and media "
                           "aren't touched. Also changeable with MENU on the TV guide. A cable box has its own "
                           "pick, on its own guide."))
        self.theme_pick.currentIndexChanged.connect(lambda _i: self._theme_preview())
        self._theme_preview()

    def _theme_preview(self) -> None:
        """The picked theme's description and five colour dots (drawn as they'll look, not mapped again)."""
        from PySide6.QtGui import QColor as RawColor, QPainter, QPixmap

        from .. import brand

        tid = self.theme_pick.currentData()
        self.theme_blurb.setText(brand.THEMES[tid].blurb + ("" if tid == brand.ACTIVE.id else
                                                            f"  (comes on when {paths.APP_NAME} restarts)"))
        d, gap = 18, 6
        pm = QPixmap(5 * d + 4 * gap + 2, d + 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(RawColor(255, 255, 255, 90))
        for k, rgb in enumerate(brand.swatch(tid)):
            p.setBrush(RawColor(*rgb))
            p.drawEllipse(1 + k * (d + gap), 1, d, d)
        p.end()
        self.theme_swatch.setPixmap(pm)

    def _theme_changed(self) -> bool:
        from .. import brand

        return bool(self.theme_pick) and self.theme_pick.currentData() != brand.ACTIVE.id

    def _restart_for_theme(self) -> None:
        """Saved a new theme: offer to restart the setup window now (and TV mode, if it's open)."""
        from .. import brand

        main = self.parent()
        tv_on = getattr(main, "tv_proc", None) is not None and main.tv_proc.poll() is None
        name = brand.THEMES[self.s.get("theme", brand.DEFAULT)].name     # (builds are modal: none runs now)
        text = (f"Restart {paths.APP_NAME} now to switch to {name}?"
                + ("\n\nTV mode is open and will be closed." if tv_on else "")
                + "\n\nOr pick No: it comes on the next time it starts.")
        if QMessageBox.question(self, "Theme", text) != QMessageBox.Yes:
            return
        if tv_on:
            main.tv_proc.terminate()
        self._restart()

    # ---------------------------------------------------------------- app menu
    def _menu_ui(self) -> None:
        from .. import desktop

        on = desktop.installed()
        self.menu_label.setText(f"{paths.APP_NAME} is in your app menu (Sound & Video / Multimedia). "
                                "Right-click it for Watch TV." if on else
                                f"Put {paths.APP_NAME} in your app menu, under Sound & Video / Multimedia.")
        self.menu_btn.setText("Remove from app menu" if on else "Add to app menu")
        d = desktop.desktop_shortcut_installed()
        self.desk_label.setText(f"There's a {paths.APP_NAME} shortcut on your desktop." if d else
                                "A double-click shortcut on your desktop (shows on KDE; GNOME hides desktop icons).")
        self.desk_btn.setText("Remove desktop shortcut" if d else "Add desktop shortcut")

    def _toggle_menu(self) -> None:
        from .. import desktop

        try:
            if desktop.installed():
                desktop.remove()
            else:
                desktop.install()
                QMessageBox.information(self, "App menu", "Added! Look under Sound & Video (GNOME) or Multimedia "
                                        f"(KDE), or just search for “{paths.APP_NAME}”.\n\nIf it doesn't show up "
                                        "straight away, log out and back in once.")
        except Exception as e:
            QMessageBox.warning(self, "App menu", f"Couldn't change the app menu: {e}")
        self._menu_ui()

    def _toggle_desktop(self) -> None:
        from .. import desktop

        try:
            if desktop.desktop_shortcut_installed():
                desktop.remove_desktop_shortcut()
            else:
                desktop.install_desktop_shortcut()
        except Exception as e:
            QMessageBox.warning(self, "Desktop shortcut", f"Couldn't make the shortcut: {e}")
        self._menu_ui()

    def _add_to_steam(self) -> None:
        from PySide6.QtGui import QGuiApplication

        from .. import steam_shortcut

        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            msg = steam_shortcut.add_to_steam()
        except steam_shortcut.SteamError as e:
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.information(self, "Add to Steam", str(e))
            return
        except Exception as e:      # unexpected: say so plainly, nothing half-written (atomic replace)
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Add to Steam", f"Couldn't add it to Steam: {e}")
            return
        QGuiApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Add to Steam", msg)

    # ---------------------------------------------------------------- updates
    def _check_updates(self) -> None:
        from .workers import UpdateWorker

        self.update_btn.setEnabled(False)
        self.update_label.setText("Checking for updates…")
        self._upd = UpdateWorker("check")
        self._upd.done.connect(self._update_checked)
        self._upd.failed.connect(self._update_failed)
        self._upd.start()

    def _update_failed(self, why: str) -> None:
        self.update_btn.setEnabled(True)
        self.update_label.setText(f"Couldn't update: {why}")

    def _update_checked(self, res) -> None:
        from .. import updater

        self.update_btn.setEnabled(True)
        if not res.behind:
            self.update_label.setText(f"✔ You have the latest version ({updater.version()}).")
            return
        if res.blocked:
            self.update_label.setText(f"{res.behind} update(s) available, but {res.blocked}. "
                                      "Ask for help updating by hand.")
            return
        self.update_label.setText(f"{res.behind} update(s) available.")
        shown = res.changes[:12]
        more = f"\n…and {len(res.changes) - len(shown)} more" if len(res.changes) > len(shown) else ""
        main = self.parent()
        tv_on = getattr(main, "tv_proc", None) is not None and main.tv_proc.poll() is None
        text = ("What's new:\n\n" + "\n".join(f"•  {c}" for c in shown) + more +
                ("\n\nThis update also clears out the old version history (on GitHub and on this computer). "
                 "Your channels, settings and media are not affected." if getattr(res, "rewritten", False) else "")
                + f"\n\nInstall now? {paths.APP_NAME} will restart (the first start after an update can take a minute)."
                + ("\n\nTV mode is open and will be closed." if tv_on else ""))
        if QMessageBox.question(self, f"Update {paths.APP_NAME}", text) != QMessageBox.Yes:
            return
        if tv_on:
            main.tv_proc.terminate()
        self._save_settings()
        from .workers import UpdateWorker

        self.update_btn.setEnabled(False)
        self.update_label.setText("Installing the update…")
        self._upd = UpdateWorker("apply")
        self._upd.done.connect(lambda _r: self._restart())
        self._upd.failed.connect(self._update_failed)
        self._upd.start()

    def _restart(self) -> None:
        from .. import updater

        self.update_label.setText("Restarting…")
        try:
            if hasattr(self.parent(), "channels"):
                model.save(self.parent().channels)
        except Exception:
            pass
        updater.restart(["setup"])

    def _slider(self, lay, label: str, value: int, maximum: int, minimum: int = 0, fmt=str) -> QSlider:
        """A labelled slider; fmt turns the value into the text shown next to it."""
        row = QHBoxLayout()
        lab = QLabel(label)
        lab.setMinimumWidth(150)
        row.addWidget(lab)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(minimum, maximum)
        sl.setValue(value)
        val = QLabel(fmt(value))
        val.setMinimumWidth(32 if fmt is str else 190)
        sl.valueChanged.connect(lambda v: val.setText(fmt(v)))
        row.addWidget(sl, 1)
        row.addWidget(val)
        lay.addLayout(row)
        return sl

    def _add_folder(self):
        self._add_to(self.folders, "Choose a TV shows folder")

    def _add_to(self, lst: QListWidget, title: str):
        d = choose_folder(self, title)
        if d and not lst.findItems(d, Qt.MatchExactly):
            lst.addItem(d)

    def _save(self):
        new_theme = self._store is None and self._theme_changed()
        self._save_settings()
        self.accept()
        if new_theme:
            self._restart_for_theme()

    def _music_ui(self, lay) -> None:
        """Settings → Music: the music folders, Scan music now, the Music channel and visualizer."""
        from .. import musiclib
        from ..tv import visualizers

        lay.addWidget(h2("Music"))
        self.music_folders = QListWidget()
        self.music_folders.addItems(self.s.get("music_folders", []))
        self.music_folders.setMaximumHeight(80)
        self.music_folders.setTextElideMode(Qt.ElideMiddle)
        self.music_folders.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.music_folders)
        row = QHBoxLayout()
        addm = button("Add folder…")
        addm.clicked.connect(lambda: self._add_to(self.music_folders, "Choose a music folder"))
        rmm = button("Remove")
        rmm.clicked.connect(lambda: [self.music_folders.takeItem(self.music_folders.row(i))
                                     for i in self.music_folders.selectedItems()])
        row.addWidget(addm)
        row.addWidget(rmm)
        row.addStretch(1)
        self.music_scan_btn = button("Scan music now")
        self.music_scan_btn.clicked.connect(self._scan_music)
        row.addWidget(self.music_scan_btn)
        lay.addLayout(row)
        n = len(musiclib.catalog().get("tracks") or []) if musiclib.folders() else 0
        self.music_status = hint((f"{n} songs found in the last scan. " if n else "")
                                 + "Folders of albums, in any layout: song details come from their tags (or the "
                                   "folder and file names), covers from cover.jpg / folder.jpg or the picture inside "
                                   "the songs. Your music files are never changed.")
        lay.addWidget(self.music_status)
        row = QHBoxLayout()
        row.addWidget(QLabel("Music channel"))
        self.music_ch = QSpinBox()
        self.music_ch.setRange(0, 999)
        self.music_ch.setSpecialValueText("none")
        self.music_ch.setValue(int(self.s.get("music_channel", 3) or 0))
        self.music_ch.setFixedWidth(110)
        row.addWidget(self.music_ch)
        row.addSpacing(20)
        row.addWidget(QLabel("Visualizer"))
        self.music_viz = QComboBox()
        self.music_viz.addItem("Random (a new one every song)", "random")
        for key, name in visualizers.NAMES:
            self.music_viz.addItem(name, key)
        self.music_viz.setCurrentIndex(max(0, self.music_viz.findData(self.s.get("music_visualizer", "random"))))
        row.addWidget(self.music_viz, 1)
        clear = button("Clear listening history…")
        clear.clicked.connect(self._clear_music)
        row.addWidget(clear)
        lay.addLayout(row)
        taken = next((c for c in model.load() if c.number == self.music_ch.value()), None)
        lay.addWidget(hint(
            "Music On Demand: every album and artist in your music folders, with mixes, favourites and search, and "
            "visualizers that dance to the music (▲▼ changes them while a song plays). In TV mode press BACK → "
            "“Switch to Music”, or tune to the Music channel (your library on shuffle; OK opens Music On Demand). "
            "0 = no channel, still in the BACK menu."
            + (f" Channel {taken.number} is “{taken.name}” at the moment, so it keeps that number." if taken else "")))

    def _vacuumtube_ui(self, lay) -> None:
        """Settings → VacuumTube: its channel, where it was found, and Download / Install the Flatpak."""
        from .. import vacuumtube as vt

        lay.addWidget(h2("VacuumTube (YouTube on the TV)"))
        row = QHBoxLayout()
        row.addWidget(QLabel("VacuumTube channel"))
        self.vt_ch = QSpinBox()
        self.vt_ch.setRange(0, 999)
        self.vt_ch.setSpecialValueText("none")
        self.vt_ch.setValue(int(self.s.get("vacuumtube_channel", 1) or 0))
        self.vt_ch.setFixedWidth(110)
        row.addWidget(self.vt_ch)
        row.addStretch(1)
        self.vt_get = button("Download VacuumTube")
        self.vt_get.clicked.connect(lambda: self._get_vacuumtube(False))
        row.addWidget(self.vt_get)
        self.vt_flat = button("Install the Flatpak instead")
        self.vt_flat.clicked.connect(lambda: self._get_vacuumtube(True))
        self.vt_flat.setVisible(bool(vt.flatpak_bin()))
        row.addWidget(self.vt_flat)
        lay.addLayout(row)
        self.vt_status = hint("")
        lay.addWidget(self.vt_status)
        self._vt_status()
        taken = next((c for c in model.load() if c.number == self.vt_ch.value()), None)
        lay.addWidget(hint(
            "VacuumTube is a free, separate app that shows YouTube the way it looks on a smart TV, made for remotes "
            "and controllers. Tune to this channel and it opens; close it (BACK on its home screen, or Select / "
            "View on a game controller) and you're back on the cable. If it isn't on this computer, the channel "
            "offers to download it (from its GitHub page; the Flatpak from Flathub if the download won't run). "
            "This channel and the news channels (below) are the only parts of the app that use the internet by "
            "themselves (On Demand's actor lookup only goes online when you say yes on screen)."
            + (f" Channel {taken.number} is “{taken.name}” at the moment, so it keeps that number." if taken else "")))

    def _retrodeck_ui(self, lay) -> None:
        """Settings → RetroDECK: its channel, whether it's installed, and the drive the games are on."""
        lay.addWidget(h2("RetroDECK (retro games)"))
        row = QHBoxLayout()
        self.rd_on, self.rd_ch = self._app_channel(row, "RetroDECK channel", "retrodeck_channel", 98)
        row.addStretch(1)
        self.rd_forget = button("Choose the drive again")
        self.rd_forget.setToolTip("Forget the drive picked for the games; the channel asks again next time "
                                  "(nothing on the drive is touched).")
        self.rd_forget.clicked.connect(self._rd_forget)
        row.addWidget(self.rd_forget)
        lay.addLayout(row)
        self.rd_screen = QCheckBox("Switch the TV to 1080p at 60 Hz (no scaling) while RetroDECK is open")
        self.rd_screen.setChecked(bool(self.s.get("retrodeck_game_screen", True)))
        self.rd_screen.setToolTip("Games need 60 Hz to run at full speed, and look stretched when the desktop is "
                                  "scaled up. Your own screen size and scaling come back when you quit RetroDECK. "
                                  "(KDE Plasma.)")
        lay.addWidget(self.rd_screen)
        row = QHBoxLayout()
        row.addWidget(QLabel("Hold Select + Start to close a game (RetroDECK) or Steam"))
        self.rd_hold = QSpinBox()
        self.rd_hold.setRange(0, 30)
        self.rd_hold.setSuffix(" seconds")
        self.rd_hold.setSpecialValueText("off")
        self.rd_hold.setValue(int(self.s.get("retrodeck_quit_hold", 6) or 0))
        self.rd_hold.setFixedWidth(140)
        self.rd_hold.setToolTip("On any game controller, while RetroDECK is open: closes the game and goes back to "
                                "RetroDECK's list (unsaved progress is lost, like a console's reset). Held in "
                                "RetroDECK's list, it closes RetroDECK and goes back to the cable. Takes effect the "
                                "next time TV mode starts.")
        row.addWidget(self.rd_hold)
        row.addStretch(1)
        lay.addLayout(row)
        self.rd_status = hint("")
        lay.addWidget(self.rd_status)
        self._rd_status()
        taken = next((c for c in model.load() if c.number == self.rd_ch.value()), None)
        lay.addWidget(hint(
            "RetroDECK is a free, separate app for playing your own retro game backups, made for controllers. "
            "Tune to this channel and press OK: the first time it installs RetroDECK (from Flathub, a big download) "
            "and asks which drive your games are on; a drive that already has a “retrodeck” folder (from another "
            "computer) is found and reused. That drive is then opened automatically whenever this app starts. "
            "Quit RetroDECK from its own menu and you're back on the cable."
            + (f" Channel {taken.number} is “{taken.name}” at the moment, so it keeps that number." if taken else "")))

    def _app_channel(self, row, label: str, key: str, default: int):
        """A tick box to switch a built-in app channel (97 Steam, 98 RetroDECK) on or off, like the live
        channels, and its number. Off is saved as channel 0; the number stays for when it's ticked again."""
        n = int(self.s.get(key, default) or 0)
        on = QCheckBox(label)
        on.setChecked(bool(n))
        num = QSpinBox()
        num.setRange(1, 999)
        num.setValue(n or default)
        num.setFixedWidth(110)
        num.setEnabled(bool(n))
        on.toggled.connect(num.setEnabled)
        row.addWidget(on)
        row.addWidget(num)
        return on, num

    def _steam_ui(self, lay) -> None:
        """Settings → Steam: its channel, whether it's on this computer, the 1080p 60 Hz switch."""
        from .. import steamapp

        lay.addWidget(h2("Steam (Big Picture)"))
        row = QHBoxLayout()
        self.steam_on, self.steam_ch = self._app_channel(row, "Steam channel", "steam_channel", 97)
        row.addStretch(1)
        lay.addLayout(row)
        self.steam_screen = QCheckBox("Switch the TV to 1080p at 60 Hz (no scaling) while Steam is open")
        self.steam_screen.setChecked(bool(self.s.get("steam_game_screen", True)))
        lay.addWidget(self.steam_screen)
        cmd = steamapp.command()
        lay.addWidget(hint(("Found: " + ("the Steam app" if cmd and "flatpak" not in cmd[0] else
                                         "Steam (Flatpak; System & fixes → Steam can swap it for the regular one)"))
                           if cmd else "Not on this computer yet (the channel installs it)."))
        taken = next((c for c in model.load() if c.number == self.steam_ch.value()), None)
        lay.addWidget(hint(
            "Tune to this channel and press OK: Steam opens in Big Picture. In Big Picture, Power → Exit Steam brings "
            "you back to the cable, and so does holding Select + Start (set above). “Exit Big Picture” leaves Steam's "
            "desktop window open instead. If Steam isn't on this computer the channel installs Fedora's Steam (adding "
            "RPM Fusion if needed; it asks for your password)."
            + (f" Channel {taken.number} is “{taken.name}” at the moment, so it keeps that number." if taken else "")))

    def _rd_status(self) -> None:
        from .. import retrodeck as rd

        bits = ["Installed." if rd.installed() else "Not on this computer yet (the channel installs it)."]
        from .. import drives

        home = rd.home_path() if rd.set_up() else ""
        drive = self.s.get("retrodeck_drive") or {}
        if not home and drive.get("uuid"):          # picked, RetroDECK's own set-up not done yet
            home = rd.find_existing(drives.mountpoint(drive["uuid"]))
        if home:
            bits.append(f"Games folder: {home}" + ("" if Path(home).is_dir() else "  (its drive isn't connected)"))
            if Path(home).is_dir() and not rd.writable(home):
                bits.append(f"⚠ Can't save there: in a terminal run  sudo chown -R $USER: \"{home}\"  once")
        if drive.get("label"):
            bits.append(f"Drive: {drive['label']}")
        self.rd_status.setText("   ·   ".join(bits))
        self.rd_forget.setEnabled(bool(drive))

    def _rd_forget(self) -> None:
        drive = self.s.pop("retrodeck_drive", None) or {}
        if drive.get("uuid"):      # stop mounting it at start too (the same as drives.forget, on our copy)
            self.s["auto_mount"] = [u for u in self.s.get("auto_mount") or [] if u != drive["uuid"]]
        settings.save(self.s)
        self._rd_status()

    def _news_ui(self, lay) -> None:
        """Settings → News channels: each one on or off, its number, and Test / Get the news tuner (both run the
        news helper as a separate process)."""
        from .. import newsfeed

        lay.addWidget(h2("News channels (live, from the internet)"))
        mine = {c.number: c for c in model.load()}
        self.news_rows = {}
        self.news_names = {}
        own = {k for k, _n in newsfeed.CUSTOM}
        checks: list = []
        own_boxes: list[QWidget] = []

        def recheck(_=None) -> None:
            for c in checks:
                c()

        for f in newsfeed.all_feeds(self.s):
            if f.key in own and not self.news_names:
                lay.addWidget(h2("Your own live channels"))
                lay.addWidget(hint(f"Up to {len(own)} channels for any live stream you like: paste its link (a "
                                   "YouTube live video, or a stream address) and give the channel a name. "
                                   "Sound-only streams get a radio screen."))
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            row = QHBoxLayout()
            if f.key in own:
                on = QCheckBox()
                on.setToolTip("On or off")
                row.addWidget(on)
                name = QLineEdit(str(self.s.get(f"news_{f.key}_name") or ""))
                name.setPlaceholderText(f"Name (or “{f.name}”)")
                name.setMaxLength(40)
                row.addWidget(name, 1)
                self.news_names[f.key] = name
            else:
                on = QCheckBox(f.name)
                row.addWidget(on, 1)
            on.setChecked(bool(self.s.get(f.on_key)))
            row.addWidget(QLabel("channel"))
            num = QSpinBox()
            num.setRange(1, 999)
            num.setValue(int(self.s.get(f.channel_key) or f.number))
            num.setFixedWidth(110)
            row.addWidget(num)
            bl.addLayout(row)
            link = QLineEdit(str(self.s.get(f"news_{f.key}_link") or ""))
            if f.key in own:
                link.setPlaceholderText("Stream link: paste a YouTube live video or a stream address")
            else:
                link.setPlaceholderText("Your own stream link (optional): paste a YouTube or stream address")
                link.setToolTip("Tried first, before the built-in sources. Leave empty to use only the built-in ones.")
            bl.addWidget(link)
            note = hint("")
            bl.addWidget(note)
            lay.addWidget(box)
            if f.key in own:
                used = bool(on.isChecked() or link.text().strip() or self.s.get(f"news_{f.key}_name"))
                box.setVisible(used or not own_boxes)      # the first one always shows
                own_boxes.append(box)

            def show(f=f, on=on, num=num, note=note, link=link):
                if link.text().strip() and newsfeed.link_source(f, link.text()) is None:
                    note.setText("That doesn't look like a web address. Copy it from the browser's address bar "
                                 "(it starts with https://).")
                    note.setVisible(True)
                    return
                c = mine.get(num.value())
                twin = next((k for k, (o, n, _l) in self.news_rows.items()
                             if k != f.key and o.isChecked() and n.value() == num.value()), None)
                if on.isChecked() and c:
                    note.setText(f"Channel {c.number} is “{c.name}” at the moment, so this one won't show on that "
                                 "number. Pick another number.")
                elif on.isChecked() and twin:
                    note.setText(f"Another live channel is on {num.value()} too. Pick another number.")
                else:
                    note.setText("")
                note.setVisible(bool(note.text()))

            on.toggled.connect(recheck)
            num.valueChanged.connect(recheck)
            link.textChanged.connect(recheck)
            checks.append(show)
            self.news_rows[f.key] = (on, num, link)
        more = button("+ Add another live channel")

        def add_one() -> None:
            hidden = [b for b in own_boxes if b.isHidden()]
            if hidden:
                hidden[0].setVisible(True)
            more.setVisible(len(hidden) > 1)

        more.clicked.connect(add_one)
        more.setVisible(any(b.isHidden() for b in own_boxes))
        mr = QHBoxLayout()
        mr.addWidget(more)
        mr.addStretch(1)
        lay.addLayout(mr)
        recheck()
        row = QHBoxLayout()
        self.news_test = button("Test the live channels")
        self.news_test.clicked.connect(lambda: self._news_run(["--test", *self._news_links(), *(
            [k for k, (on, _n, _l) in self.news_rows.items() if on.isChecked()]
            or [k for k, (_o, _n, ln) in self.news_rows.items() if k not in own or ln.text().strip()])]))
        row.addWidget(self.news_test)
        self.news_tools = button("Get the news tuner now")
        self.news_tools.clicked.connect(lambda: self._news_run(["--get-tools"]))
        row.addWidget(self.news_tools)
        row.addStretch(1)
        lay.addLayout(row)
        self.news_status = hint("Ready." if newsfeed.tools_ready() else
                                "The news tuner (yt-dlp, about 3 MB) downloads the first time a channel needs it.")
        lay.addWidget(self.news_status)
        lay.addWidget(hint(
            "Live news inside TV mode, like any other channel: static while it tunes in, then the picture (the BBC "
            "World Service is radio, with its own screen). They're the only channels that use the internet, and "
            "only while you're on one: a separate helper does the online part, so everything else still works with "
            "no network. Each one is off until you tick it. The guide lists them as LIVE. Al Jazeera plays its own "
            "stream; Global News and CBC News play their YouTube live streams, using the free yt-dlp tool (downloaded "
            "once, kept up to date by itself). If a channel won't play, paste a link that works in your browser (a "
            "YouTube live video, or a stream address) into its box: it's tried first. Test checks the links as typed."))

    def _news_links(self) -> list[str]:
        """The stream links as typed (not saved yet), for the Test button."""
        return [a for k, (_o, _n, ln) in self.news_rows.items() for a in ("--link", f"{k}={ln.text().strip()}")]

    def _news_run(self, args: list[str]) -> None:
        from .workers import NewsWorker

        if getattr(self, "_news_worker", None) is not None and self._news_worker.isRunning():
            return
        self.news_test.setEnabled(False)
        self.news_tools.setEnabled(False)
        self.news_status.setText("Testing (a few seconds per channel)…" if args[0] == "--test" else "Connecting…")
        results: list[str] = []
        w = NewsWorker(args)

        def line(text: str) -> None:
            if text.startswith(("OK ", "FAILED ")):
                ok, _, rest = text.partition(" ")
                _key, _, rest = rest.partition(" ")
                results.append(("✔ " if ok == "OK" else "✘ ") + rest)
                self.news_status.setText("\n".join(results))
            elif text == "READY":
                self.news_status.setText("The news tuner is ready.")
            else:
                self.news_status.setText(text + "…")

        def done(_ok: bool) -> None:
            self.news_test.setEnabled(True)
            self.news_tools.setEnabled(True)

        w.line.connect(line)
        w.done.connect(done)
        self._news_worker = w
        w.start()

    def _vt_status(self) -> None:
        from .. import vacuumtube as vt

        inst = vt.find()
        if inst is None:
            self.vt_status.setText("Not on this computer yet.")
            self.vt_get.setText("Download VacuumTube")
        else:
            how = {"appimage": "AppImage", "system": "installed app", "flatpak": "Flatpak"}[inst.kind]
            self.vt_status.setText(f"Found: {how}  ({inst.where})")
            self.vt_get.setText("Download the newest VacuumTube" if inst.ours else "Download the AppImage anyway")

    def _get_vacuumtube(self, flatpak: bool) -> None:
        from .workers import VacuumTubeWorker

        if getattr(self, "_vt_worker", None) is not None and self._vt_worker.isRunning():
            return
        self.vt_get.setEnabled(False)
        self.vt_flat.setEnabled(False)
        self.vt_status.setText("Connecting…")
        w = VacuumTubeWorker(flatpak)
        w.progress.connect(self.vt_status.setText)

        def done(_where: str) -> None:
            self.vt_get.setEnabled(True)
            self.vt_flat.setEnabled(True)
            self._vt_status()

        def failed(why: str) -> None:
            self.vt_get.setEnabled(True)
            self.vt_flat.setEnabled(True)
            self.vt_status.setText(f"Couldn't get VacuumTube: {why}")

        w.finished_ok.connect(done)
        w.failed.connect(failed)
        self._vt_worker = w
        w.start()

    def _books_ui(self, lay) -> None:
        """Settings → Audiobooks: the audiobook folders, Scan audiobooks now, the channel and the speed."""
        from .. import booklib

        lay.addWidget(h2("Audiobooks"))
        self.book_folders = QListWidget()
        self.book_folders.addItems(self.s.get("book_folders", []))
        self.book_folders.setMaximumHeight(80)
        self.book_folders.setTextElideMode(Qt.ElideMiddle)
        self.book_folders.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.book_folders)
        row = QHBoxLayout()
        addb = button("Add folder…")
        addb.clicked.connect(lambda: self._add_to(self.book_folders, "Choose an audiobooks folder"))
        rmb = button("Remove")
        rmb.clicked.connect(lambda: [self.book_folders.takeItem(self.book_folders.row(i))
                                     for i in self.book_folders.selectedItems()])
        row.addWidget(addb)
        row.addWidget(rmb)
        row.addStretch(1)
        self.book_scan_btn = button("Scan audiobooks now")
        self.book_scan_btn.clicked.connect(lambda: self._scan_music(books=True))
        row.addWidget(self.book_scan_btn)
        lay.addLayout(row)
        n = len(booklib.catalog().get("albums") or []) if booklib.folders() else 0
        self.book_status = hint((f"{n} books found in the last scan. " if n else "")
                                + "A folder per book (one file per chapter, CD1/CD2 folders are fine) or single files "
                                  "with chapters inside (.m4b). Authors come from the tags or the folder above the "
                                  "book; descriptions from desc.txt or metadata.opf; covers as for music.")
        lay.addWidget(self.book_status)
        row = QHBoxLayout()
        row.addWidget(QLabel("Audiobooks channel"))
        self.book_ch = QSpinBox()
        self.book_ch.setRange(0, 999)
        self.book_ch.setSpecialValueText("none")
        self.book_ch.setValue(int(self.s.get("book_channel", 2) or 0))
        self.book_ch.setFixedWidth(110)
        row.addWidget(self.book_ch)
        row.addSpacing(20)
        row.addWidget(QLabel("Listening speed"))
        self.book_speed = QComboBox()
        from ..tv.bookdemand import SPEEDS

        for v in SPEEDS:
            self.book_speed.addItem(f"{v:g}×" + ("  (normal)" if v == 1 else ""), v)
        cur = float(self.s.get("book_speed", 1.0) or 1.0)
        self.book_speed.setCurrentIndex(min(range(len(SPEEDS)), key=lambda k: abs(SPEEDS[k] - cur)))
        row.addWidget(self.book_speed)
        row.addStretch(1)
        clear = button("Clear listening places…")
        clear.clicked.connect(self._clear_books)
        row.addWidget(clear)
        lay.addLayout(row)
        lay.addWidget(hint(
            "Every book in your audiobook folders, with your place kept in each one (to the second), chapters, a "
            "sleep timer and the speed (also in MENU while listening). In TV mode press BACK → “Switch to "
            "Audiobooks”, or tune to this channel (your books one after another; OK opens one)."))

    def _clear_books(self) -> None:
        from .. import booklib

        r = QMessageBox.question(self, "Clear listening places",
                                 "Forget where you are in every audiobook on this computer, and which ones you've "
                                 "finished?\n(Favourites stay.)")
        if r == QMessageBox.Yes:
            booklib.clear_history()

    def _make_room_ui(self, lay) -> None:
        """The built-in channels moved to 3 Music, 4 On Demand, 5 the guide (1 and 2 are kept for channels
        still to come). Offer to move the owner's channels that sit on 1–5 up out of the way."""
        clash = [c for c in model.load() if c.number <= model.RESERVED_UP_TO]
        if not clash:
            return
        row = QHBoxLayout()
        first = "1 VacuumTube, " if not paths.XCABLE else ""
        note = hint(f"Channels 1–{model.RESERVED_UP_TO} are for the built-in channels ({first}2 Audiobooks, 3 Music, "
                    f"4 On Demand, 5 the guide), but {len(clash)} of your channels use "
                    "those numbers, so the built-in ones are hidden there.")
        row.addWidget(note, 1)
        btn = button(f"Move my channels up to start at {model.RESERVED_UP_TO + 1}…")
        btn.clicked.connect(lambda: self._make_room(btn, note))
        row.addWidget(btn)
        lay.addLayout(row)

    def _make_room(self, btn, note) -> None:
        chans = model.load()
        moves = model.make_room_moves(chans)
        if not moves:
            return
        text = "\n".join(f"  {old} → {new}   {name}" for name, old, new in moves[:14])
        if len(moves) > 14:
            text += f"\n  … and {len(moves) - 14} more"
        r = QMessageBox.question(self, "Move channels up",
                                 f"Every channel keeps its order and moves up by the same amount:\n\n{text}\n\n"
                                 "Afterwards press “Build all changed” in the main window so the schedules "
                                 "use the new numbers (shows keep their place).")
        if r != QMessageBox.Yes:
            return
        model.make_room(chans)
        btn.setEnabled(False)
        note.setText("Done. Press “Build all changed” in the main window when you close Settings.")

    def _scan_music(self, books: bool = False) -> None:
        from .workers import MusicScanWorker

        lst = self.book_folders if books else self.music_folders
        btn = self.book_scan_btn if books else self.music_scan_btn
        status = self.book_status if books else self.music_status
        key = "book_folders" if books else "music_folders"
        what = "audiobook" if books else "music"
        folders = [lst.item(i).text() for i in range(lst.count())]
        if not folders:
            QMessageBox.information(self, f"Scan {what}", f"Add a{'n' if books else ''} {what} folder first.")
            return
        s = settings.load()
        s[key] = folders                        # the scan reads the saved list
        settings.save(s)
        self.s[key] = folders
        btn.setEnabled(False)
        status.setText(f"Reading your {what} folders…")
        worker = MusicScanWorker(books=books)
        setattr(self, "_bworker" if books else "_mworker", worker)

        def progress(i, n, where):
            status.setText(f"Reading your {what} folders…  {i}" + (f" of {n}" if n else "") + " files"
                           + (f"  ({where})" if where else ""))

        def done(count):
            btn.setEnabled(True)
            if books:
                from .. import booklib

                nb = len(booklib.catalog().get("albums") or [])
                status.setText(f"Done: {nb} books ({count} files). They're on the Audiobooks channel now.")
            else:
                status.setText(f"Done: {count} songs. They're in Music On Demand now.")

        def failed(err):
            btn.setEnabled(True)
            status.setText(f"The scan failed: {err}")
        self._mworker = worker
        self._mworker.progress.connect(progress)
        self._mworker.done.connect(done)
        self._mworker.failed.connect(failed)
        self._mworker.start()

    def _clear_music(self) -> None:
        from .. import musiclib

        r = QMessageBox.question(self, "Clear listening history",
                                 "Forget what you've played in Music On Demand on this computer?\n"
                                 "(“Recently played”, “Most played” and “Continue listening” start empty again; "
                                 "favourites stay.)")
        if r == QMessageBox.Yes:
            musiclib.clear_history()

    def _nfo_maker(self) -> None:
        from .nfo_maker_dialog import NfoMakerDialog

        NfoMakerDialog(self).exec()

    def _nfo_log(self) -> None:
        f = paths.data_dir() / "logs" / "episode_lookup.log"
        try:
            text = f.read_text()[-20000:]
        except OSError:
            text = ""
        dlg = QDialog(self)
        dlg.setWindowTitle("Episode list lookups")
        dlg.resize(820, 480)
        lay = QVBoxLayout(dlg)
        lay.addWidget(hint("Every time the episode info maker went on the internet: when, which site, and what "
                           "it asked for."))
        box = QPlainTextEdit(text or "No lookups yet.")
        box.setReadOnly(True)
        lay.addWidget(box, 1)
        ok = button("Close", "primary")
        ok.clicked.connect(dlg.accept)
        lay.addWidget(ok, 0, Qt.AlignRight)
        dlg.exec()

    def _sort_titles(self) -> None:
        from .subgenre_dialog import SubgenreDialog

        SubgenreDialog(self).exec()

    def _forget_actors(self) -> None:
        from .. import actors

        r = QMessageBox.question(self, "Forget fetched actor info",
                                 "Delete the actor photos and details looked up from the internet on this "
                                 "computer?\n(Their pages will offer the lookup again.)")
        if r == QMessageBox.Yes:
            n = actors.forget_all()
            QMessageBox.information(self, "Forget fetched actor info", f"Removed {n} looked-up actor"
                                    f"{'' if n == 1 else 's'}.")

    def _actor_log(self) -> None:
        f = paths.data_dir() / "logs" / "actor_fetch.log"
        try:
            text = f.read_text()[-20000:]
        except OSError:
            text = ""
        dlg = QDialog(self)
        dlg.setWindowTitle("Actor lookups")
        dlg.resize(820, 480)
        lay = QVBoxLayout(dlg)
        lay.addWidget(hint("Every time an actor was looked up on the internet: when, who, and which sites."))
        box = QPlainTextEdit(text or "No lookups yet.")
        box.setReadOnly(True)
        lay.addWidget(box, 1)
        ok = button("Close", "primary")
        ok.clicked.connect(dlg.accept)
        lay.addWidget(ok, 0, Qt.AlignRight)
        dlg.exec()

    def _clear_ondemand(self) -> None:
        from .. import ondemand

        r = QMessageBox.question(self, "Clear viewing history",
                                 "Forget where you stopped and what you've watched in On Demand on this computer?"
                                 "\n(“Continue watching” starts empty again.)")
        if r == QMessageBox.Yes:
            ondemand.clear_history()

    def _save_settings(self):
        self.s["library_folders"] = [self.folders.item(i).text() for i in range(self.folders.count())]
        self.s["movie_folders"] = [self.mfolders.item(i).text() for i in range(self.mfolders.count())]
        self.s["commercial_folders"] = [self.cfolders.item(i).text() for i in range(self.cfolders.count())]
        self.s["music_folders"] = [self.music_folders.item(i).text() for i in range(self.music_folders.count())]
        self.s["music_channel"] = self.music_ch.value()
        self.s["music_visualizer"] = self.music_viz.currentData()
        self.s["book_folders"] = [self.book_folders.item(i).text() for i in range(self.book_folders.count())]
        self.s["book_channel"] = self.book_ch.value()
        if hasattr(self, "vt_ch"):
            self.s["vacuumtube_channel"] = self.vt_ch.value()
        if hasattr(self, "rd_ch"):
            self.s["retrodeck_channel"] = self.rd_ch.value() if self.rd_on.isChecked() else 0
            self.s["retrodeck_game_screen"] = self.rd_screen.isChecked()
            self.s["retrodeck_quit_hold"] = self.rd_hold.value()
        if hasattr(self, "steam_ch"):
            self.s["steam_channel"] = self.steam_ch.value() if self.steam_on.isChecked() else 0
            self.s["steam_game_screen"] = self.steam_screen.isChecked()
        for key, (on, num, link) in getattr(self, "news_rows", {}).items():
            self.s[f"news_{key}_on"] = on.isChecked()
            self.s[f"news_{key}_channel"] = num.value()
            self.s[f"news_{key}_link"] = link.text().strip()
        for key, name in getattr(self, "news_names", {}).items():
            self.s[f"news_{key}_name"] = " ".join(name.text().split())
        self.s["book_speed"] = float(self.book_speed.currentData())
        self.s["launch_into_tv"] = self.launch_tv.isChecked()
        self.s["remember_last_channel"] = self.remember.isChecked()
        self.s["keep_awake"] = self.keep_awake.isChecked()
        self.s["keep_awake_hours"] = int(self.awake_hours.currentData())
        self.s["hwdec"] = self.hwdec.currentData()
        self.s["volume"] = self.volume.value()
        self.s["hiss_volume"] = self.hiss.value()
        self.s["ad_volume"] = self.ad_volume.value()
        self.s["guide_channel"] = self.guide.value()
        self.s["ondemand_channel"] = self.ondemand.value()
        self.s["ondemand_preview_after"] = self.od_after.value()
        self.s["ondemand_preview_for"] = self.od_for.value()
        self.s["ondemand_music_volume"] = self.od_music.value()
        self.s["ondemand_preview_volume"] = self.od_pvol.value()
        self.s["ondemand_actor_fetch"] = self.od_fetch.isChecked()
        self.s["nfo_lookup"] = self.nfo_lookup.isChecked()
        self.s["guide_music"] = self.gmusic.currentData()
        self.s["guide_preview"] = self.gpreview.isChecked()
        self.s["guide_audio"] = self.gaudio.currentData()
        self.s["ads_products"] = self.products.currentData()
        self.s["restricted_pin"] = self.pin.text().strip() or "69"
        self.s["relock_minutes"] = int(self.relock.currentData())
        self.s["steam_window"] = self.steam_window.currentData()
        self.s["guide_preview_step"] = int(self.gpreview_step.currentData())
        self.s["guide_preview_seconds"] = int(self.gpreview_secs.value())
        if getattr(self, "theme_pick", None) is not None:
            self.s["theme"] = self.theme_pick.currentData()
        if hasattr(self, "auto_mount_libs"):
            self.s["auto_mount_libraries"] = self.auto_mount_libs.isChecked()
        if self._store is not None:
            self._store(self.s)
            return
        settings.save(self.s)
        try:                                   # a library folder on a drive that's open now: mounted at start too
            from .. import drives

            if drives.remember_library_drives():
                self.s["auto_mount"] = settings.load().get("auto_mount", [])
        except Exception:
            pass


# ------------------------------------------------------------------ clean up


class CleanupDialog(QDialog):
    """Find broken, leftover, empty or clashing channels and fix the ticked ones."""

    def __init__(self, channels: list[model.Channel], parent=None):
        from .. import cleanup

        super().__init__(parent)
        self.channels = channels
        self.setWindowTitle("Clean up channels")
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        lay.addWidget(theme.ChromeLabel("CLEAN UP", 26))
        self.issues = cleanup.find_issues(channels)
        self.boxes: list[tuple[QCheckBox, object]] = []
        if not self.issues:
            lay.addWidget(QLabel("✔  Everything looks tidy: no broken, leftover, empty or clashing channels."))
        else:
            lay.addWidget(hint("Untick anything you want to keep as it is. Your shows and films are never touched."))
            for it in self.issues:
                cb = QCheckBox(it.text)
                cb.setChecked(it.checked)
                cb.setStyleSheet("QCheckBox { padding: 6px 0; }")
                lay.addWidget(cb)
                self.boxes.append((cb, it))
        self.log = QLabel("")
        self.log.setObjectName("dim")
        self.log.setWordWrap(True)
        lay.addWidget(self.log)
        row = QHBoxLayout()
        row.addStretch(1)
        close = button("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        self.go = button("Clean up selected", "primary")
        self.go.setVisible(bool(self.issues))
        self.go.clicked.connect(self._fix)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.changed = False

    def _fix(self) -> None:
        import threading

        from PySide6.QtCore import QObject, Signal

        from .. import cleanup

        for cb, it in self.boxes:
            it.checked = cb.isChecked()
            cb.setEnabled(False)
        self.go.setEnabled(False)
        self.log.setText("Cleaning up…")
        lines: list[str] = []

        class Bridge(QObject):
            finished = Signal()

        self._bridge = Bridge()
        self._bridge.finished.connect(lambda: self._done(lines))

        def work():
            try:
                from .. import upkeep

                with upkeep.schedule_lock(wait=600) as _got:
                    cleanup.fix(self.issues, self.channels, lines.append)
            except Exception as e:
                lines.append(f"Something went wrong: {e}")
            self._bridge.finished.emit()

        threading.Thread(target=work, daemon=True).start()

    def _done(self, lines: list[str]) -> None:
        self.changed = True
        self.log.setText("Done.\n" + "\n".join("•  " + ln for ln in lines))


class DeleteChannelsDialog(QDialog):
    """Tick the channels to delete ("Mark for deletion…"), with Select all / Select none."""

    def __init__(self, channels: list[model.Channel], parent=None):
        from PySide6.QtWidgets import QScrollArea, QWidget

        super().__init__(parent)
        self.channels = sorted(channels, key=lambda c: c.number)
        self.setWindowTitle("Mark for deletion")
        self.setMinimumSize(560, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(theme.ChromeLabel("MARK FOR DELETION", 26))
        lay.addWidget(hint("Tick the channels to delete. Your shows, films and settings are never touched, "
                           "and you can build new channels afterwards."))
        body = QWidget()
        body.setObjectName("deleteBody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(4, 4, 4, 4)
        self.boxes: list[tuple[QCheckBox, model.Channel]] = []
        for ch in self.channels:
            cb = QCheckBox(f"{ch.number}   {ch.name}   ·  {ch.content_text}")
            cb.setStyleSheet("QCheckBox { padding: 6px 0; }")
            cb.toggled.connect(self._update)
            bl.addWidget(cb)
            self.boxes.append((cb, ch))
        bl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setObjectName("deleteScroll")
        scroll.setStyleSheet("QScrollArea#deleteScroll, QWidget#deleteBody { background: transparent; }")
        scroll.setWidget(body)
        lay.addWidget(scroll, 1)

        row = QHBoxLayout()
        all_ = button("Select all")
        all_.clicked.connect(lambda: self._set_all(True))
        none = button("Select none")
        none.clicked.connect(lambda: self._set_all(False))
        row.addWidget(all_)
        row.addWidget(none)
        row.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.go = button("Delete", "danger")
        self.go.clicked.connect(self._confirm)
        row.addWidget(self.go)
        lay.addLayout(row)
        self._update()

    def chosen(self) -> list[model.Channel]:
        return [ch for cb, ch in self.boxes if cb.isChecked()]

    def _set_all(self, on: bool) -> None:
        for cb, _ch in self.boxes:
            cb.setChecked(on)

    def _update(self, *_a) -> None:
        n = len(self.chosen())
        self.go.setEnabled(n > 0)
        self.go.setText(f"Delete {n} channel{'s' if n != 1 else ''}" if n else "Delete")

    def _confirm(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        chosen = self.chosen()
        n = len(chosen)
        names = "\n".join(f"•  {c.number} {c.name}" for c in chosen[:12]) + ("\n…" if n > 12 else "")
        box = QMessageBox(QMessageBox.Warning, "Mark for deletion",
                          f"Delete {'all ' if n == len(self.channels) else ''}{n} channel{'s' if n != 1 else ''}?",
                          parent=self)
        box.setInformativeText(f"{names}\n\nTheir schedules and time blocks are deleted, and this can't be undone. "
                               "Your shows, films, settings and PIN are not touched.")
        yes = box.addButton(f"Delete {n} channel{'s' if n != 1 else ''}", QMessageBox.DestructiveRole)
        no = box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() is yes:
            self.accept()
