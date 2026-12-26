"""Settings → TV library → "Episode info maker…": episode .nfo files for shows numbered straight through
(anime 1 to 170), see getsome/nfo_maker.py (the files) and getsome/episode_lookup.py (the lookup).

The window: pick a show; each video gets its number (from its name, its rip date or its place in the folder,
and any number can be typed over); look the show up (asks first, names the site) and fetch its episode list
(asks again); check the files and the episode titles side by side; Write. Only .nfo files are written, copies
of the ones replaced are kept, and "Undo a write…" puts them back. Videos are never renamed, moved or changed.
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .. import episode_lookup, library, nfo_maker, paths
from .dialogs import button, choose_folder, h2, hint

COL_TICK, COL_FILE, COL_DATE, COL_NUM, COL_EP, COL_NOW = range(6)
WARN = "#ff5c8a"


class _Job(QObject):
    """Run fn() on a thread; hand ("ok", result) or ("err", message) back to the window."""
    done = Signal(object)

    def start(self, fn) -> None:
        import threading

        def work():
            try:
                res = ("ok", fn())
            except Exception as e:          # shown to the owner, nothing is retried by itself
                res = ("err", str(e) or e.__class__.__name__)
            self.done.emit(res)

        threading.Thread(target=work, daemon=True).start()


def ask_to_go_online(parent, title: str, question: str, detail: str) -> bool:
    """The confirm box in front of every lookup. No is the default button."""
    box = QMessageBox(QMessageBox.Question, title, question, QMessageBox.Yes | QMessageBox.No, parent)
    box.setInformativeText(detail)
    box.setDefaultButton(QMessageBox.No)
    box.button(QMessageBox.Yes).setText("Yes, look it up")
    box.button(QMessageBox.No).setText("No")
    return box.exec() == QMessageBox.Yes


class NfoMakerDialog(QDialog):
    def __init__(self, parent=None, folder: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("Episode info maker")
        self.resize(1180, 780)
        self.folder: Path | None = None
        self.files: list[nfo_maker.EpisodeFile] = []
        self.numbers: dict[Path, int | None] = {}
        self.edits: dict[Path, int | None] = {}       # numbers typed in the table
        self.ticks: dict[Path, bool] = {}             # ticks changed by hand
        self.episodes: list[dict] = []
        self.picked: list[dict] = []                  # the show(s) the episode list came from
        self._filling = False
        self._row_files: list[nfo_maker.EpisodeFile] = []
        self._job: _Job | None = None

        lay = QVBoxLayout(self)
        lay.addWidget(h2("Episode info maker"))
        lay.addWidget(hint("For shows numbered straight through, like anime ripped as episodes 1 to 170. Pick the "
                           "show, check that each video has the right number, look up the episode list, and "
                           "write an info file (.nfo) for every episode: season 1, its number, title, air date "
                           "and plot. Only info files are written; your videos are never renamed or moved, and "
                           "“Undo a write…” puts back the info files that were there before."))

        row = QHBoxLayout()
        row.addWidget(QLabel("Show"))
        self.show_box = QComboBox()
        self.show_box.addItem("Pick a show…", "")
        for sh in sorted(library.cached() or [], key=lambda s: s.title.lower()):
            self.show_box.addItem(sh.title, sh.folder)
        self.show_box.currentIndexChanged.connect(lambda _i: self._pick_show())
        row.addWidget(self.show_box, 1)
        other = button("Another folder…")
        other.clicked.connect(self._other_folder)
        row.addWidget(other)
        lay.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("Number the videos by"))
        self.mode = QComboBox()
        for m in nfo_maker.MODES:
            self.mode.addItem(nfo_maker.MODE_LABELS[m], m)
        self.mode.currentIndexChanged.connect(lambda _i: self._mode_changed())
        row.addWidget(self.mode, 1)
        self.first_label = QLabel("first number")
        row.addWidget(self.first_label)
        self.first = QSpinBox()
        self.first.setRange(1, 9999)
        self.first.valueChanged.connect(lambda _v: self._renumber())
        row.addWidget(self.first)
        lay.addLayout(row)

        self.lookup_on = episode_lookup.lookup_allowed()
        row = QHBoxLayout()
        row.addWidget(QLabel("Look it up as"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("The show's name")
        row.addWidget(self.name, 1)
        row.addWidget(QLabel("on"))
        self.source = QComboBox()
        for s in episode_lookup.SOURCES.values():
            self.source.addItem(s.name, s.key)
            self.source.setItemData(self.source.count() - 1, f"{s.host}: {s.about}", Qt.ToolTipRole)
        row.addWidget(self.source)
        self.search_b = button("Search for the show…")
        self.search_b.clicked.connect(self._search)
        row.addWidget(self.search_b)
        lay.addLayout(row)
        self.net_note = hint("Looking up goes on the internet, so it asks you first every time and names the "
                             "site. Nothing else here goes online." if self.lookup_on else
                             "Looking up episode lists is turned off in Settings → TV library, so titles can't "
                             "be fetched. You can still number the videos and write info files with numbers.")
        lay.addWidget(self.net_note)
        for w in (self.name, self.source, self.search_b):
            w.setVisible(self.lookup_on)

        self.results_hint = hint("Tick the show that matches. If the site splits it into parts (some anime are "
                                 "listed as one entry per part), tick every part; they're joined oldest first.")
        self.results = QListWidget()
        self.results.setMaximumHeight(140)
        self.get_b = button("Get the episode list…", "primary")
        self.get_b.clicked.connect(self._get_episodes)
        lay.addWidget(self.results_hint)
        lay.addWidget(self.results)
        row = QHBoxLayout()
        row.addWidget(self.get_b)
        row.addStretch(1)
        lay.addLayout(row)
        self._show_results(False)

        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Write", "Video", "File date", "No.", "Episode from the list",
                                              "Info file there now"])
        hdr = self.table.horizontalHeader()
        for c, mode in ((COL_TICK, QHeaderView.ResizeToContents), (COL_FILE, QHeaderView.Stretch),
                        (COL_DATE, QHeaderView.ResizeToContents), (COL_NUM, QHeaderView.ResizeToContents),
                        (COL_EP, QHeaderView.Stretch), (COL_NOW, QHeaderView.Stretch)):
            hdr.setSectionResizeMode(c, mode)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                   | QAbstractItemView.AnyKeyPressed)
        self.table.itemChanged.connect(self._item_changed)
        lay.addWidget(self.table, 1)
        lay.addWidget(hint("Double-click a number to type the right one (empty = no number). Red numbers are used "
                           "by more than one video; those aren't written until you fix them."))

        row = QHBoxLayout()
        self.tvshow_cb = QCheckBox("Also write the show's own info file (tvshow.nfo) if it has none")
        self.tvshow_cb.setChecked(True)
        row.addWidget(self.tvshow_cb)
        row.addStretch(1)
        self.write_b = button("Write info files", "primary")
        self.write_b.clicked.connect(self._write)
        row.addWidget(self.write_b)
        undo_b = button("Undo a write…")
        undo_b.clicked.connect(self._undo)
        row.addWidget(undo_b)
        ren_b = button("Rename videos…")
        ren_b.setToolTip("Rename the videos to “Show - S01E001” … (or another style) by their numbers here, for TinyMediaManager's "
                         "absolute order. Shows every old and new name first; Undo puts them back.")
        ren_b.clicked.connect(self._rename)
        row.addWidget(ren_b)
        unren_b = button("Undo a rename…")
        unren_b.clicked.connect(self._undo_rename)
        row.addWidget(unren_b)
        close = button("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)

        self._mode_changed(refill=False)
        if folder:
            self._load(Path(folder))
        else:
            self._refresh()

    # ------------------------------------------------------------------ picking the show

    def _pick_show(self) -> None:
        f = self.show_box.currentData()
        if f:
            self._load(Path(f))

    def _other_folder(self) -> None:
        start = str(self.folder) if self.folder else ((library.folders() or [""])[0])
        d = choose_folder(self, "Choose a show folder", start)
        if d:
            self._load(Path(d))

    def _load(self, folder: Path) -> None:
        new = self.folder != folder
        self.folder = folder
        i = self.show_box.findData(str(folder))
        if i >= 0 and i != self.show_box.currentIndex():
            self.show_box.blockSignals(True)
            self.show_box.setCurrentIndex(i)
            self.show_box.blockSignals(False)
        if new:
            self.edits, self.ticks, self.episodes, self.picked = {}, {}, [], []
            self.name.setText(nfo_maker.show_name(folder))
            self._show_results(False)
        self.files = nfo_maker.scan_folder(folder, self.name.text())
        if new and self.mode.currentData() == "names" and self.files:
            # names with no numbers at all: counting in folder order is the better start
            if not any(f.name_number for f in self.files):
                self.mode.setCurrentIndex(nfo_maker.MODES.index("folder"))
                return
        self._renumber()

    def _mode_changed(self, refill: bool = True) -> None:
        counting = self.mode.currentData() != "names"
        self.first_label.setVisible(counting)
        self.first.setVisible(counting)
        self.edits = {}
        if refill:
            self._renumber()

    def _renumber(self) -> None:
        self.numbers = nfo_maker.number(self.files, self.mode.currentData(), self.first.value())
        self.numbers.update(self.edits)
        self._refresh()

    # ------------------------------------------------------------------ the table

    def _rows(self) -> list[tuple[nfo_maker.EpisodeFile, int | None, dict | None, bool]]:
        """(file, number, episode from the list, write it?) per video."""
        dups = nfo_maker.duplicates(self.numbers)
        eps = nfo_maker.by_number(self.episodes)
        out = []
        order = sorted(self.files, key=lambda f: (self.numbers.get(f.path) is None, self.numbers.get(f.path) or 0,
                                                  nfo_maker._natural(f.rel)))
        self._row_files = order                   # the table lists the videos by number
        for f in order:
            n = self.numbers.get(f.path)
            ep = eps.get(n) if n is not None else None
            auto = n is not None and n not in dups and ep is not None and not f.special
            tick = self.ticks.get(f.path, auto) and n is not None and n not in dups
            out.append((f, n, ep, tick))
        return out

    def _refresh(self) -> None:
        self._filling = True
        try:
            rows = self._rows()
            dups = nfo_maker.duplicates(self.numbers)
            self.table.setRowCount(len(rows))
            for r, (f, n, ep, tick) in enumerate(rows):
                it = QTableWidgetItem()
                it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                it.setCheckState(Qt.Checked if tick else Qt.Unchecked)
                self.table.setItem(r, COL_TICK, it)
                self._ro(r, COL_FILE, f.rel + ("   (special)" if f.special else ""))
                self._ro(r, COL_DATE, time.strftime("%Y-%m-%d %H:%M", time.localtime(f.mtime)))
                num = QTableWidgetItem("" if n is None else str(n))
                num.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                num.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if n is not None and n in dups:
                    num.setForeground(QBrush(QColor(WARN)))
                    num.setToolTip("More than one video has this number")
                elif n is not None and f.name_season and f.name_number is None:
                    num.setToolTip(f"The name says season {f.name_season} episode {f.name_episode}; counted on "
                                   f"from the last episode of the season before it in this folder.")
                elif n is None and f.name_season:
                    num.setToolTip(f"The name says season {f.name_season} episode {f.name_episode}, which isn't a "
                                   f"straight-through number. Type the number, or number by rip order.")
                self.table.setItem(r, COL_NUM, num)
                if ep:
                    marks = [m for m, on in (("filler", ep.get("filler")), ("recap", ep.get("recap"))) if on]
                    text = ep.get("title") or f"Episode {n}"
                    if ep.get("aired"):
                        text += f"   ·   {ep['aired']}"
                    if marks:
                        text += f"   ({', '.join(marks)})"
                elif self.episodes and n is not None:
                    text = "not in the list"
                else:
                    text = ""
                self._ro(r, COL_EP, text)
                now = f.nfo_now
                if now:
                    se = f"S{now.get('season') or '?'}E{now.get('episode') or '?'}"
                    self._ro(r, COL_NOW, f"{se}  {now.get('title') or ''}".strip())
                else:
                    self._ro(r, COL_NOW, "none")
        finally:
            self._filling = False
        self._summarise(rows)

    def _ro(self, r: int, c: int, text: str) -> None:
        it = QTableWidgetItem(text)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        it.setToolTip(text)
        self.table.setItem(r, c, it)

    def _summarise(self, rows) -> None:
        if not self.folder:
            self.summary.setText("Pick a show to start.")
            self.write_b.setEnabled(False)
            return
        numbered = sum(1 for _f, n, _e, _t in rows if n is not None)
        dups = nfo_maker.duplicates(self.numbers)
        ticked = sum(1 for *_x, t in rows if t)
        season_style = sum(1 for f, n, _e, _t in rows if n is None and f.name_season)
        parts = [f"{len(rows)} videos", f"{numbered} numbered"]
        if dups:
            parts.append(f"{len(dups)} number{'s' if len(dups) != 1 else ''} used twice")
        if self.episodes:
            title = " + ".join(p["title"] for p in self.picked) or "the list"
            parts.append(f"{title}: {len(self.episodes)} episodes")
        parts.append(f"{ticked} to write")
        text = " · ".join(parts)
        if season_style and self.mode.currentData() == "names":
            text += (f"\n{season_style} video{'s have' if season_style != 1 else ' has'} a season-style name "
                     f"(like S02E05), not a straight-through number. “The order they were ripped” can number "
                     f"them from the file dates (a rename doesn't change those), or type the numbers in.")
        if not self.files:
            text = "No videos found in this folder."
        self.summary.setText(text)
        self.write_b.setEnabled(ticked > 0)

    def _item_changed(self, it: QTableWidgetItem) -> None:
        if self._filling:
            return
        f = self._row_files[it.row()]
        if it.column() == COL_TICK:
            self.ticks[f.path] = it.checkState() == Qt.Checked
            self._refresh()
        elif it.column() == COL_NUM:
            t = it.text().strip()
            self.edits[f.path] = int(t) if t.isdigit() and int(t) > 0 else None
            self.numbers[f.path] = self.edits[f.path]
            self._refresh()

    # ------------------------------------------------------------------ the lookup (asks first, every time)

    def _busy(self, on: bool, text: str = "") -> None:
        for w in (self.search_b, self.get_b, self.write_b):
            w.setEnabled(not on)
        if text:
            self.net_note.setText(text)
        if not on:
            self._summarise(self._rows())

    def _search(self) -> None:
        q = self.name.text().strip()
        if not q:
            QMessageBox.information(self, "Look it up", "Type the show's name first.")
            return
        src = episode_lookup.SOURCES[self.source.currentData()]
        if not ask_to_go_online(self, "Search on the internet?", f"Search {src.name} for “{q}”?",
                                f"This contacts {src.host} and nothing else ({src.about}). It sends only the "
                                f"name you typed. Nothing is written to your files."):
            return
        token = episode_lookup.grant(src.key, "search")
        self._busy(True, f"Searching {src.host}…")
        self._job = _Job()
        self._job.done.connect(lambda res, s=src: self._searched(s, res))
        self._job.start(lambda: episode_lookup.search(token, src.key, q))

    def _searched(self, src, res) -> None:
        self._busy(False, f"Searched {src.host}. Every lookup is listed in the log (Settings → TV library).")
        kind, val = res
        if kind == "err":
            QMessageBox.warning(self, "Search", f"{src.host} couldn't be searched just now:\n{val}")
            return
        self.results.clear()
        for i, sh in enumerate(val):
            bits = [sh["title"] + (f" ({sh['year']})" if sh.get("year") else "")]
            if sh.get("kind"):
                bits.append(sh["kind"])
            if sh.get("episodes"):
                bits.append(f"{sh['episodes']} episodes")
            if sh.get("studio"):
                bits.append(sh["studio"])
            it = QListWidgetItem("   ·   ".join(bits))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if i == 0 else Qt.Unchecked)
            it.setData(Qt.UserRole, sh)
            it.setToolTip((sh.get("plot") or "")[:600])
            self.results.addItem(it)
        if not val:
            QMessageBox.information(self, "Search", f"{src.name} found nothing called “{self.name.text().strip()}”. "
                                                    f"Try another spelling, or the other site.")
        self._show_results(bool(val))

    def _show_results(self, on: bool) -> None:
        for w in (self.results_hint, self.results, self.get_b):
            w.setVisible(on)

    def _ticked_results(self) -> list[dict]:
        out = [self.results.item(i).data(Qt.UserRole) for i in range(self.results.count())
               if self.results.item(i).checkState() == Qt.Checked]
        return sorted(out, key=lambda s: (s.get("premiered") or "9999", s.get("year") or 9999))

    def _get_episodes(self) -> None:
        picked = self._ticked_results()
        if not picked:
            QMessageBox.information(self, "Episode list", "Tick the show that matches first.")
            return
        src = episode_lookup.SOURCES[picked[0]["source"]]
        names = " + ".join(f"“{p['title']}”" for p in picked)
        if not ask_to_go_online(self, "Download the episode list?", f"Download the episode list of {names} "
                                f"from {src.name}?",
                                f"This contacts {src.host} and nothing else. Nothing is written to your files "
                                f"until you press “Write info files”."):
            return
        token = episode_lookup.grant(src.key, "episodes")
        ids = [p["id"] for p in picked]
        self._busy(True, f"Getting the episode list from {src.host}…")
        self._job = _Job()
        self._job.done.connect(lambda res, s=src, p=picked: self._got_episodes(s, p, res))
        self._job.start(lambda: episode_lookup.episodes(token, src.key, ids))

    def _got_episodes(self, src, picked, res) -> None:
        self._busy(False, f"Got the list from {src.host}. Every lookup is listed in the log (Settings → TV library).")
        kind, val = res
        if kind == "err":
            QMessageBox.warning(self, "Episode list", f"The episode list couldn't be fetched from {src.host}:\n{val}")
            return
        if not val:
            QMessageBox.information(self, "Episode list", f"{src.name} has no episodes listed for that show.")
            return
        self.episodes, self.picked, self.ticks = val, picked, {}
        self._refresh()

    # ------------------------------------------------------------------ writing and undo

    def _write(self) -> None:
        if not self.folder:
            return
        show_title = self.name.text().strip() or nfo_maker.show_name(self.folder)
        tv = self.folder / "tvshow.nfo"
        if tv.is_file():
            show_title = nfo_maker.show_name(self.folder)
        plan, replace = [], 0
        for f, n, ep, tick in self._rows():
            if not tick or n is None:
                continue
            nfo = f.path.with_suffix(".nfo")
            replace += 1 if nfo.exists() else 0
            plan.append((nfo, nfo_maker.episode_xml(ep or {}, n, show_title)))
        if not plan:
            return
        if self.tvshow_cb.isChecked() and self.picked and not tv.exists():
            first = dict(self.picked[0])
            first["title"] = show_title
            plan.append((tv, nfo_maker.tvshow_xml(first)))
        extra = (f"\n\n{replace} of them replace info files that are there now. Copies of those are kept in "
                 f"{paths.APP_NAME}'s own folder, and “Undo a write…” puts them back.") if replace else ""
        r = QMessageBox.question(self, "Write info files",
                                 f"Write {len(plan)} info file{'s' if len(plan) != 1 else ''} in "
                                 f"“{self.folder.name}”?{extra}\n\nVideos aren't renamed, moved or changed.")
        if r != QMessageBox.Yes:
            return
        res = nfo_maker.write(self.folder, plan)
        msg = f"Wrote {res['written']} info file{'s' if res['written'] != 1 else ''}."
        if res["errors"]:
            msg += f"\n\n{len(res['errors'])} couldn't be written:\n" + "\n".join(
                f"• {Path(p).name}: {e}" for p, e in res["errors"][:6])
        msg += "\n\nPress Rescan in “Add shows” so the channels and On Demand pick up the new episode numbers."
        QMessageBox.information(self, "Write info files", msg)
        self.ticks = {}
        self._load(self.folder)

    def _undo(self) -> None:
        runs = nfo_maker.runs()
        if not runs:
            QMessageBox.information(self, "Undo a write", "Nothing to undo: no info files have been written here yet.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Undo a write")
        dlg.resize(640, 360)
        lay = QVBoxLayout(dlg)
        lay.addWidget(hint("Pick a write to undo. Info files it replaced are put back and the ones it made are "
                           "removed. Any that were changed since (by TinyMediaManager or by hand) are left as "
                           "they are."))
        lst = QListWidget()
        for run in runs:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(run["at"]))
            it = QListWidgetItem(f"{when}   ·   {Path(run['folder']).name}   ·   {run['count']} files")
            it.setData(Qt.UserRole, run["dir"])
            lst.addItem(it)
        lst.setCurrentRow(0)
        lay.addWidget(lst, 1)
        row = QHBoxLayout()
        go = button("Undo this write", "primary")
        go.clicked.connect(dlg.accept)
        cancel = button("Cancel")
        cancel.clicked.connect(dlg.reject)
        row.addStretch(1)
        row.addWidget(go)
        row.addWidget(cancel)
        lay.addLayout(row)
        if dlg.exec() != QDialog.Accepted or not lst.currentItem():
            return
        res = nfo_maker.undo(lst.currentItem().data(Qt.UserRole))
        msg = f"Put back {res['restored']} and removed {res['removed']} info files."
        if res["skipped"]:
            msg += f"\n\n{len(res['skipped'])} were changed since, so they were left as they are."
        if res["errors"]:
            msg += f"\n\n{len(res['errors'])} couldn't be changed:\n" + "\n".join(
                f"• {Path(p).name}: {e}" for p, e in res["errors"][:6])
        QMessageBox.information(self, "Undo a write", msg)
        if self.folder:
            self.ticks = {}
            self._load(self.folder)

    # ------------------------------------------------------------------ renaming (owner's press only)

    def _rename(self) -> None:
        if not self.folder:
            return
        show_title = self.name.text().strip() or nfo_maker.show_name(self.folder)
        scheme = getattr(self, "_rename_scheme", "sxe")
        if not any(nfo_maker.rename_plan(self.files, self.numbers, show_title, sc) for sc in nfo_maker.RENAME_SCHEMES):
            QMessageBox.information(self, "Rename videos", "Nothing to rename: every numbered video already has "
                                    "its straight-through name (videos with no number or a red number are skipped).")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Rename videos")
        dlg.resize(820, 540)
        lay = QVBoxLayout(dlg)
        pick = QHBoxLayout()
        pick.addWidget(QLabel("Name style"))
        style = QComboBox()
        for sc in nfo_maker.RENAME_SCHEMES:
            style.addItem(nfo_maker.RENAME_LABELS[sc], sc)
        style.setCurrentIndex(nfo_maker.RENAME_SCHEMES.index(scheme) if scheme in nfo_maker.RENAME_SCHEMES else 0)
        pick.addWidget(style, 1)
        lay.addLayout(pick)
        about = hint("")
        lay.addWidget(about)
        lst = QListWidget()
        lay.addWidget(lst, 1)
        trouble = hint("")
        lay.addWidget(trouble)
        row = QHBoxLayout()
        go = button("Rename", "primary")
        go.clicked.connect(dlg.accept)
        cancel = button("Cancel")
        cancel.clicked.connect(dlg.reject)
        row.addStretch(1)
        row.addWidget(go)
        row.addWidget(cancel)
        lay.addLayout(row)
        state = {"plan": []}

        def fill() -> None:
            plan = nfo_maker.rename_plan(self.files, self.numbers, show_title, style.currentData())
            state["plan"] = plan
            problems = nfo_maker.rename_problems(plan)
            vids = sum(1 for o, _n in plan if o.suffix.lower() in nfo_maker.media_index.VIDEO_EXTS)
            about.setText(f"{vids} videos and {len(plan) - vids} side files (info, subtitles, pictures with the "
                          f"same name) get new names in the folders they're in now. Nothing is moved, changed or "
                          f"deleted, and “Undo a rename…” puts the old names back.")
            lst.clear()
            for o, n in plan:
                lst.addItem(f"{Path(o).relative_to(self.folder)}   →   {Path(n).name}")
            trouble.setText(("Can't rename yet:\n" + "\n".join(f"• {p}" for p in problems[:8])) if problems
                            else ("" if plan else "Nothing to rename in this style: the names already match it."))
            trouble.setVisible(bool(problems) or not plan)
            go.setEnabled(bool(plan) and not problems)

        style.currentIndexChanged.connect(lambda _i: fill())
        fill()
        if dlg.exec() != QDialog.Accepted or not state["plan"]:
            return
        self._rename_scheme = style.currentData()
        res = nfo_maker.rename(self.folder, state["plan"])
        msg = f"Renamed {res['renamed']} file{'s' if res['renamed'] != 1 else ''}."
        if res["errors"]:
            msg += f"\n\n{len(res['errors'])} couldn't be renamed:\n" + "\n".join(
                f"• {Path(p).name if p else ''} {e}".strip() for p, e in res["errors"][:6])
        msg += "\n\nIn TinyMediaManager, set the show to absolute order and turn its renamer off before scraping."
        QMessageBox.information(self, "Rename videos", msg)
        self.ticks, self.edits = {}, {}
        self._load(self.folder)

    def _undo_rename(self) -> None:
        runs = nfo_maker.rename_runs()
        if not runs:
            QMessageBox.information(self, "Undo a rename", "Nothing to undo: no videos have been renamed here yet.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Undo a rename")
        dlg.resize(640, 360)
        lay = QVBoxLayout(dlg)
        lay.addWidget(hint("Pick a rename to undo. Every file gets its old name back, unless it's gone or its old "
                           "name is taken again."))
        lst = QListWidget()
        for run in runs:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(run["at"]))
            it = QListWidgetItem(f"{when}   ·   {Path(run['folder']).name}   ·   {run['count']} files")
            it.setData(Qt.UserRole, run["dir"])
            lst.addItem(it)
        lst.setCurrentRow(0)
        lay.addWidget(lst, 1)
        row = QHBoxLayout()
        go = button("Undo this rename", "primary")
        go.clicked.connect(dlg.accept)
        cancel = button("Cancel")
        cancel.clicked.connect(dlg.reject)
        row.addStretch(1)
        row.addWidget(go)
        row.addWidget(cancel)
        lay.addLayout(row)
        if dlg.exec() != QDialog.Accepted or not lst.currentItem():
            return
        res = nfo_maker.rename_undo(lst.currentItem().data(Qt.UserRole))
        msg = f"Gave {res['restored']} file{'s' if res['restored'] != 1 else ''} their old names back."
        if res["skipped"]:
            msg += f"\n\n{len(res['skipped'])} were left as they are (gone, or the old name is taken)."
        if res["errors"]:
            msg += f"\n\n{len(res['errors'])} couldn't be renamed back."
        QMessageBox.information(self, "Undo a rename", msg)
        if self.folder:
            self.ticks, self.edits = {}, {}
            self._load(self.folder)
