"""Setup window: channel list on the left, channel editor on the right.

Three tabs (owner, 21 Dec): Current (what's on the air, as it always was), Future (a whole new schedule made
and built without touching what's on; Export puts it on the air at once) and Last (the one the last export
replaced, to restore). See schedules.py. The window's thread follows the tab (paths.set_thread_schedule), so
channels.json, confs and "needs build" all refer to the tab's schedule; FS42 itself only ever runs for the
Future schedule in a child process."""

from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QProgressDialog, QSplitter, QStackedWidget, QTabBar, QVBoxLayout, QWidget,
)

from ..brand import restyle
from .. import builder, channel_writer, model, paths, schedules
from ..paths import CURRENT, FUTURE, LAST
from ..tv import overlays
from . import theme
from .channel_editor import ChannelEditor
from .dialogs import BuildDialog, NewChannelDialog, SettingsDialog, ShowPicker, button, ensure_library, h2, hint


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{paths.APP_NAME} - Channel Setup")
        self.resize(1200, 780)
        self.mode = CURRENT
        paths.set_thread_schedule(None)
        self.channels = model.load()
        self.rows: list = []              # what each list row is: a channel or a special channel
        self.tv_proc: subprocess.Popen | None = None

        bg = theme.SynthBackground()
        self.setCentralWidget(bg)
        outer = QVBoxLayout(bg)
        outer.setContentsMargins(22, 14, 22, 18)
        outer.setSpacing(12)

        # header
        head = QHBoxLayout()
        logo = theme.NeonLabel(paths.APP_NAME.upper(), "numbers", 54, theme.PINK)
        head.addWidget(logo)
        tag = QVBoxLayout()
        tag.addStretch(1)
        tag.addWidget(theme.ChromeLabel("CABLE  TV  SYSTEM", 16))
        sub = QLabel("CHANNEL SETUP")
        sub.setStyleSheet(restyle(f"color: {theme.CYAN}; letter-spacing: 6px; font-size: 11px;"))
        tag.addWidget(sub)
        tag.addStretch(1)
        head.addLayout(tag)
        head.addStretch(1)
        settings_btn = button("Settings")
        settings_btn.clicked.connect(self._settings)
        head.addWidget(settings_btn)
        self.watch_btn = button("▶  Watch TV", "primary")
        self.watch_btn.setMinimumHeight(44)
        self.watch_btn.setStyleSheet("font-size: 16px; padding: 8px 22px;")
        theme.glow(self.watch_btn)
        self.watch_btn.clicked.connect(self._watch)
        head.addWidget(self.watch_btn)
        outer.addLayout(head)

        # Current / Future / Last schedules
        tabs_row = QHBoxLayout()
        self.tabbar = QTabBar()
        self.tabbar.setObjectName("scheduleTabs")
        for label in ("Current schedule", "Future schedule", "Last schedule"):
            self.tabbar.addTab(label)
        self.tabbar.setTabToolTip(0, "What's on the air: TV mode and the cable boxes play this.")
        self.tabbar.setTabToolTip(1, "Make a whole new line-up without touching what's on the air, then Export it.")
        self.tabbar.setTabToolTip(2, "The schedule your last export replaced: restore it if the new one plays wrong.")
        self.tabbar.currentChanged.connect(self._switch_mode)
        tabs_row.addWidget(self.tabbar)
        self.tab_note = hint("")
        tabs_row.addWidget(self.tab_note, 1)
        outer.addLayout(tabs_row)
        if paths.XCABLE:                    # XCable stays as it was unless the owner asks
            self.tabbar.hide()
            self.tab_note.hide()

        # drag the divider to give the channel list or the editor more room
        body = QSplitter(Qt.Horizontal)
        body.setHandleWidth(10)
        body.setChildrenCollapsible(False)

        # channel list
        left = QFrame()
        left.setObjectName("panel")
        left.setMinimumWidth(230)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(14, 14, 14, 14)
        ll.addWidget(h2("Channels"))
        self.guide_note = hint("")
        ll.addWidget(self.guide_note)
        self.list = QListWidget()
        self.list.setIconSize(QSize(64, 40))
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self._select)
        ll.addWidget(self.list, 1)
        new = button("+ New channel", "primary")
        new.clicked.connect(self._new_channel)
        ll.addWidget(new)
        self.new_btn = new
        auto = button("Auto-create channels…")
        auto.setToolTip("Point it at your library, say how many channels, and it suggests channels of similar\n"
                        "shows (and movie channels for films). You can edit everything before it creates them.")
        auto.clicked.connect(self.auto_create)
        ll.addWidget(auto)
        self.auto_btn = auto
        self.build_all_btn = button("Build all changed")
        self.build_all_btn.clicked.connect(self._build_changed)
        ll.addWidget(self.build_all_btn)
        rebuild = button("Rebuild all channels…")
        rebuild.setToolTip("Rebuild every channel, e.g. after an update or after changing commercial settings.\n"
                           "Shows that play in order keep their place.")
        rebuild.clicked.connect(self.rebuild_all)
        ll.addWidget(rebuild)
        self.rebuild_btn = rebuild
        self.new_eps_btn = button("Check for new episodes")
        self.new_eps_btn.setToolTip("Bought more of a series? This finds new episodes in shows that are\n"
                                    "already on channels and rebuilds those channels to add them.")
        self.new_eps_btn.clicked.connect(self._new_eps_clicked)
        self._found_eps: list = []
        ll.addWidget(self.new_eps_btn)
        recheck_btn = button("Recheck files…")
        recheck_btn.setToolTip("Changed or replaced some video files (added subtitles, a better copy, a new format)?\n"
                               "This re-reads them, fixes wrong lengths and old break positions, and rebuilds\n"
                               "only the channels that use them. In-order shows keep their place.")
        recheck_btn.clicked.connect(self.recheck_files)
        ll.addWidget(recheck_btn)
        self.recheck_btn = recheck_btn
        self.print_btn = None
        if not paths.XCABLE:                    # XCable stays as it is unless the owner asks (owner, 2 Dec)
            sched = button("Print schedule…")
            sched.setToolTip("A day's line-up for this channel or every channel, as a PDF to read or print.")
            sched.clicked.connect(self._print_schedule)
            ll.addWidget(sched)
            self.print_btn = sched
        mark = button("Mark for deletion…")
        mark.setToolTip("Tick the channels you want gone and delete them in one go.\n"
                        "Your shows and films are never touched.")
        mark.clicked.connect(self.delete_channels)
        ll.addWidget(mark)
        self.mark_btn = mark
        # Future tab
        self.copy_btn = button("Copy current schedule")
        self.copy_btn.setToolTip("Start from what's on the air: the same channels, already built, with in-order\n"
                                 "shows where they are now. Replaces what's in the Future schedule.")
        self.copy_btn.clicked.connect(self._copy_current)
        ll.addWidget(self.copy_btn)
        self.erase_btn = button("Erase future schedule…", "danger")
        self.erase_btn.setToolTip("Start the Future schedule again with no channels. Your media is never touched.")
        self.erase_btn.clicked.connect(self._erase_future)
        ll.addWidget(self.erase_btn)
        self.export_btn = button("Export to current  ▶", "primary")
        self.export_btn.setToolTip("Put the Future schedule on the air now. TV mode and the cable boxes switch to\n"
                                   "it right away; what's on now moves to the Last tab.")
        self.export_btn.clicked.connect(self._export)
        ll.addWidget(self.export_btn)
        # Last tab
        self.restore_btn = button("Restore the Last schedule…", "primary")
        self.restore_btn.clicked.connect(self._restore_last)
        ll.addWidget(self.restore_btn)
        body.addWidget(left)

        # editor / empty state
        self.stack = QStackedWidget()
        empty = QFrame()
        empty.setObjectName("panel")
        el = QVBoxLayout(empty)
        el.addStretch(1)
        el.addWidget(theme.NeonLabel("NO SIGNAL", "numbers", 70, theme.CYAN), 0, Qt.AlignHCenter)
        msg = hint("Create your first channel: pick a style, give it a number, add some shows, and build.")
        msg.setAlignment(Qt.AlignCenter)
        el.addWidget(msg)
        first = button("+ New channel", "primary")
        first.clicked.connect(self._new_channel)
        el.addWidget(first, 0, Qt.AlignHCenter)
        el.addStretch(1)
        self.stack.addWidget(empty)
        self.editor = ChannelEditor()
        self.editor.changed.connect(self._refresh_list)
        self.editor.build_requested.connect(lambda: self._build([self._current()]))
        self.editor.delete_requested.connect(self._delete)
        self.stack.addWidget(self.editor)
        from .schedule_tabs import LastPanel, SpecialPanel

        self.special_panel = SpecialPanel()
        self.special_panel.saved.connect(self._special_saved)
        self.special_panel.open_current.connect(self._special_on_current)
        self.stack.addWidget(self.special_panel)          # index 2
        self.last_panel = LastPanel()
        self.last_panel.restore.connect(self._restore_last)
        self.stack.addWidget(self.last_panel)             # index 3
        self.empty_msg = msg
        body.addWidget(self.stack)
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setSizes([330, 870])
        outer.addWidget(body, 1)

        self._apply_mode_buttons()
        self._refresh_list()
        if self.rows:
            self.list.setCurrentRow(0)
            self._select(0)
        self._start_upkeep()
        from PySide6.QtCore import QTimer

        QTimer.singleShot(1200, self._offer_app_menu)

    def _offer_app_menu(self) -> None:
        ""f"Once: offer to put {paths.APP_NAME} in the app menu (it's also in Settings > Shortcuts)."""
        from PySide6.QtWidgets import QMessageBox

        from .. import desktop, settings

        s = settings.load()
        if s.get("menu_offered") or desktop.installed():
            return
        s["menu_offered"] = True
        settings.save(s)
        if QMessageBox.question(self, "App menu", f"Add {paths.APP_NAME} to your app menu (Sound & Video / Multimedia)?\n\n"
                                "You can change this any time in Settings > Shortcuts.") == QMessageBox.Yes:
            try:
                desktop.install()
            except Exception as e:
                QMessageBox.warning(self, "App menu", f"Couldn't add it: {e}")

    # ---------------------------------------------------------------- upkeep
    def _start_upkeep(self) -> None:
        """Schedules run out after about a week; top them up (or rebuild expired ones)."""
        from .workers import UpkeepSignals

        self.upkeep = UpkeepSignals(self)
        self.upkeep.done.connect(self._upkeep_done)
        self._upkeep_note = "\nChecking schedules…"
        self._refresh_list()
        self.upkeep.start()

    def _upkeep_done(self, names: list) -> None:
        # upkeep saved fresh build info for the channels it rebuilt; take it over
        if names and self.mode == CURRENT:
            fresh = {c.name: c for c in model.load()}
            for ch in self.channels:
                f = fresh.get(ch.name)
                if ch.name in names and f is not None:
                    ch.built_hash, ch.built_name, ch.built_films = f.built_hash, f.built_name, f.built_films
                    for mine, theirs in zip(ch.all_show_refs(), f.all_show_refs()):
                        mine.start_pending = theirs.start_pending
        self._upkeep_note = f"\nUpdated schedules: {', '.join(names)}" if names else ""
        self._refresh_list()
        self._check_new_episodes(ask=False)       # quietly, after upkeep has finished

    # ---------------------------------------------------------------- new episodes
    def _check_new_episodes(self, ask: bool) -> None:
        from .. import new_episodes
        from .workers import Background

        if getattr(self, "_eps_job", None) is not None:
            return
        self.new_eps_btn.setEnabled(False)
        self.new_eps_btn.setText("Checking for new episodes…")
        self._eps_job = Background(self)
        self._eps_job.done.connect(lambda found: self._new_episodes_done(found or [], ask))
        self._eps_job.start(lambda: new_episodes.find(force=ask))

    def _new_eps_clicked(self) -> None:
        if self._found_eps:
            self._offer_new_episodes(self._found_eps)       # found by the startup check
        else:
            self._check_new_episodes(ask=True)

    def _set_new_eps_button(self, found: list) -> None:
        self._found_eps = found
        self.new_eps_btn.setEnabled(True)
        self.new_eps_btn.setText(f"New episodes found ({len(found)} show{'s' if len(found) != 1 else ''})…"
                                 if found else "Check for new episodes")
        self.new_eps_btn.setObjectName("primary" if found else "")
        self.new_eps_btn.style().unpolish(self.new_eps_btn)
        self.new_eps_btn.style().polish(self.new_eps_btn)

    def _new_episodes_done(self, found: list, ask: bool) -> None:
        self._eps_job = None
        self._set_new_eps_button(found)
        if ask:
            self._offer_new_episodes(found)

    def _offer_new_episodes(self, found: list) -> None:
        from PySide6.QtWidgets import QMessageBox

        from .. import new_episodes

        if not found:
            QMessageBox.information(self, "New episodes", "No new episodes in the shows on your channels.\n\n"
                                    "(Brand-new shows: use Rescan in “Add shows”.)")
            return
        names = {c.name: c for f in found for c in f.channels}
        lines = [f"•  {f.title}: {f.new} new episode{'s' if f.new != 1 else ''}  "
                 f"(on {', '.join(str(c.number) + ' ' + c.name for c in f.channels)})" for f in found]
        if QMessageBox.question(self, "New episodes",
                                "\n".join(lines) + f"\n\nAdd them now? This rebuilds {len(names)} channel"
                                f"{'s' if len(names) != 1 else ''}. In-order shows keep their place; the new "
                                "episodes slot in by season and episode number.") != QMessageBox.Yes:
            return
        new_episodes.refresh_library(found)
        chans = [c for c in self.channels if c.name in names]
        self._set_new_eps_button([])
        self._build(chans)

    @staticmethod
    def _guide_text() -> str:
        from .. import cablebox

        conf = cablebox.config()
        if conf:
            return f"Cable box: Watch TV shows {conf.get('name')}'s channels ({paths.in_settings('Head-end / Cable box')})."
        from .. import settings

        s = settings.load()
        mine = {c.number for c in model.load()}
        keys = ((() if paths.XCABLE else (("retrodeck_channel", "RetroDECK"), ("steam_channel", "Steam"),
                                         ("vacuumtube_channel", "VacuumTube")))
                + (("book_channel", "Audiobooks"), ("music_channel", "Music"), ("ondemand_channel", "On Demand"),
                   ("guide_channel", "TV guide")))
        bits = [f"{int(s.get(k) or 0)} {name}" for k, name in keys
                if int(s.get(k) or 0) and int(s.get(k) or 0) not in mine]
        from .. import newsfeed

        bits += [f"{n} {f.name.split(' (')[0]} (live)" for f, n in newsfeed.enabled() if n not in mine]
        return ("Built-in channels: " + "  ·  ".join(bits) + " (see Settings)." if bits
                else "Built-in channels are off or covered by your own (see Settings).")

    # ---------------------------------------------------------------- list
    def _current(self) -> model.Channel | None:
        row = self.list.currentRow()
        if 0 <= row < len(self.rows) and isinstance(self.rows[row], model.Channel):
            return self.rows[row]
        return None

    def _show_channel(self, ch: model.Channel | None) -> None:
        """Select a channel's row (rows also hold the special channels)."""
        row = next((i for i, r in enumerate(self.rows) if r is ch), -1) if ch is not None else -1
        if row < 0 and self.rows:
            row = 0
        self.list.setCurrentRow(row)
        self._select(row)

    def _state(self, ch: model.Channel) -> tuple[str, str]:
        if self.mode == LAST:
            return "kept", theme.DIM
        if not ch.has_content:
            return ("no movies" if ch.kind == model.MOVIES else "no shows"), theme.DIM
        if not ch.built_hash:
            return "not built", theme.SUN
        if channel_writer.needs_build(ch) or any(s.start_pending for s in ch.all_show_refs()):
            return "needs build", theme.SUN
        return ("on the air" if self.mode == CURRENT else "built"), "#7cff4f"

    def _refresh_list(self) -> None:
        cur = self.rows[self.list.currentRow()] if 0 <= self.list.currentRow() < len(self.rows) else None
        self.channels.sort(key=lambda c: c.number)
        self.list.blockSignals(True)
        self.list.clear()
        from PySide6.QtGui import QPixmap

        from .schedule_tabs import specials_for

        try:
            specials = specials_for(self.mode)
        except Exception as e:                 # never let a settings problem hide the channels
            import logging

            logging.getLogger("getsome.gui").warning("special channels: %s", e)
            specials = []
        mine = {c.number: c for c in self.channels}
        # a special channel on a number that one of your channels uses doesn't show there in TV mode: still
        # listed (its settings live here), saying so
        for sp in specials:
            if sp.number and sp.number in mine:
                sp.detail = f"not shown: your “{mine[sp.number].name}” is on {sp.number}"
        rows: list = list(self.channels) + list(specials)
        rows.sort(key=lambda r: (r.number == 0, r.number))
        self.rows = rows
        for r in rows:
            if isinstance(r, model.Channel):
                state, _color = self._state(r)
                it = QListWidgetItem(f"{r.name}\n{r.content_text} · {state}")
                img = overlays.neon_image(str(r.number), "numbers", 30, overlays.PINK)
            else:
                it = QListWidgetItem(f"{r.name}\n{r.subtitle}")
                color = QColor(theme.DIM) if r.read_only else overlays.CYAN
                img = overlays.neon_image(str(r.number) if r.number else "OFF", "numbers", 30, color)
                if r.read_only:
                    it.setForeground(QColor(theme.DIM))
            it.setIcon(QIcon(QPixmap.fromImage(img)))
            it.setToolTip(it.text().replace("\n", " · "))
            it.setSizeHint(QSize(280, 54))
            self.list.addItem(it)
        if cur is not None:
            same = next((i for i, r in enumerate(rows) if r is cur or (
                not isinstance(r, model.Channel) and not isinstance(cur, model.Channel)
                and (r.section, r.name) == (cur.section, cur.name))), -1)
            if same >= 0:
                self.list.setCurrentRow(same)
        self.list.blockSignals(False)
        if self.mode == CURRENT:
            # the built-in channels have their own rows now, so this only says what's going on (cable box, upkeep)
            from .. import cablebox

            box = self._guide_text() if cablebox.config() else ""
            self.guide_note.setText((box + getattr(self, "_upkeep_note", "")).strip())
        else:                                  # the note next to the tabs says what this tab is
            self.guide_note.setText("")
        self.guide_note.setVisible(bool(self.guide_note.text()))
        changed = [c for c in self.channels if self._state(c)[0] in ("not built", "needs build")]
        self.build_all_btn.setText(f"Build all changed ({len(changed)})" if changed else "Everything is built")
        self.build_all_btn.setEnabled(bool(changed))
        if self.list.currentRow() < 0:
            self.stack.setCurrentIndex(3 if self.mode == LAST else 0)
            if self.mode == LAST:
                self.last_panel.load(None, len(self.channels))

    def _select(self, row: int) -> None:
        r = self.rows[row] if 0 <= row < len(self.rows) else None
        if self.mode == LAST:
            self.last_panel.load(r if isinstance(r, model.Channel) else None, len(self.channels))
            self.stack.setCurrentIndex(3)
        elif isinstance(r, model.Channel):
            self.editor.load(r, self.channels)
            self.stack.setCurrentIndex(1)
        elif r is not None:
            self.special_panel.load(self.mode, r)
            self.stack.setCurrentIndex(2)
        else:
            self.stack.setCurrentIndex(0)

    def _special_saved(self) -> None:
        self._refresh_list()

    def _special_on_current(self, section: str) -> None:
        """From a greyed built-in channel on the Future tab: the same row on the Current tab, to change it."""
        if self.mode == FUTURE:
            model.save(self.channels)
        self._enter_mode(CURRENT)
        row = next((i for i, r in enumerate(self.rows) if not isinstance(r, model.Channel) and r.section == section), -1)
        if row >= 0:
            self.list.setCurrentRow(row)
            self._select(row)

    # ---------------------------------------------------------------- schedules (tabs)
    def _apply_mode_buttons(self) -> None:
        cur, fut, last = self.mode == CURRENT, self.mode == FUTURE, self.mode == LAST
        for b in (self.new_btn, self.auto_btn, self.build_all_btn, self.rebuild_btn):
            b.setVisible(not last)
        for b in (self.new_eps_btn, self.recheck_btn, self.mark_btn, self.print_btn):
            if b is not None:
                b.setVisible(cur)
        for b in (self.copy_btn, self.erase_btn, self.export_btn):
            b.setVisible(fut)
        self.restore_btn.setVisible(last)
        self.restore_btn.setEnabled(schedules.exists(LAST))
        self.rebuild_btn.setText("Rebuild all channels…")
        self.tab_note.setText({
            CURRENT: "On the air now.",
            FUTURE: "Make and build a new line-up here; your current one keeps playing. Export puts it on the air.",
            LAST: "The schedule your last export replaced, kept as a restart point.",
        }[self.mode])
        self.empty_msg.setText(
            "Create your first channel: pick a style, give it a number, add some shows, and build."
            if cur else "The Future schedule is empty. Make channels with “+ New channel”, or start from what's on "
                        "now with “Copy current schedule”.")

    def _switch_mode(self, index: int) -> None:
        which = (CURRENT, FUTURE, LAST)[index]
        if which == self.mode:
            return
        if self.mode != LAST:
            model.save(self.channels)            # (the editor saves as you go; this is belt and braces)
        if which == FUTURE and not schedules.exists(FUTURE):
            if not self._run_schedule_job("Preparing the Future schedule…", schedules.make_blank_future):
                self.tabbar.blockSignals(True)
                self.tabbar.setCurrentIndex((CURRENT, FUTURE, LAST).index(self.mode))
                self.tabbar.blockSignals(False)
                return
        self._enter_mode(which)

    def _enter_mode(self, which: str) -> None:
        self.mode = which
        paths.set_thread_schedule(None if which == CURRENT else which)
        self.channels = schedules.load_channels(which)
        idx = (CURRENT, FUTURE, LAST).index(which)
        if self.tabbar.currentIndex() != idx:
            self.tabbar.blockSignals(True)
            self.tabbar.setCurrentIndex(idx)
            self.tabbar.blockSignals(False)
        self._apply_mode_buttons()
        self.list.setCurrentRow(-1)
        self._refresh_list()
        if self.rows:
            self.list.setCurrentRow(0)
            self._select(0)
        else:
            self._select(-1)

    def _run_schedule_job(self, text: str, fn) -> bool:
        """Copy / erase / export / restore with a busy window; False (and a message) if it failed."""
        from .workers import ScheduleSwapWorker

        dlg = QProgressDialog(text, None, 0, 0, self)
        dlg.setWindowTitle(paths.APP_NAME)
        dlg.setMinimumDuration(0)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumWidth(420)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        out: dict = {}
        worker = ScheduleSwapWorker(fn)
        worker.done.connect(lambda err: out.update(done=True, err=err))
        worker.finished.connect(dlg.close)
        worker.start()
        while worker.isRunning() or "done" not in out:
            dlg.exec()
        worker.wait()
        if out.get("err"):
            QMessageBox.warning(self, paths.APP_NAME, out["err"])
            return False
        return True

    def _copy_current(self) -> None:
        if self.channels and QMessageBox.question(
                self, "Copy current schedule",
                f"Replace the {len(self.channels)} channel{'s' if len(self.channels) != 1 else ''} in the Future "
                "schedule with a copy of what's on the air now?") != QMessageBox.Yes:
            return
        if self._run_schedule_job("Copying the current schedule…", schedules.copy_current_to_future):
            self._enter_mode(FUTURE)

    def _erase_future(self) -> None:
        if QMessageBox.question(
                self, "Erase future schedule",
                "Start the Future schedule again with no channels?\n\nWhat's on the air now isn't touched, "
                "and neither is your media.") != QMessageBox.Yes:
            return
        if self._run_schedule_job("Erasing the Future schedule…", schedules.erase_future):
            self._enter_mode(FUTURE)

    def _export(self) -> None:
        model.save(self.channels)
        if not self.channels and QMessageBox.question(
                self, "Export to current",
                "The Future schedule has no channels. Exporting it leaves TV mode with only the built-in channels "
                "(On Demand, Music and the rest).\n\nExport it anyway?", QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        pending = [c for c in self.channels if c.has_content and self._state(c)[0] in ("not built", "needs build")]
        if pending:
            names = ", ".join(f"{c.number} {c.name}" for c in pending[:8]) + (" …" if len(pending) > 8 else "")
            r = QMessageBox.question(self, "Export to current",
                                     f"{len(pending)} channel{'s' if len(pending) != 1 else ''} in the Future schedule "
                                     f"{'aren' if len(pending) != 1 else 'isn'}'t built yet: {names}\n\n"
                                     "Build them first? (Unbuilt channels stay off the air until they're built.)",
                                     QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes:
                self._build(pending)
        if QMessageBox.question(
                self, "Export to current",
                "Put the Future schedule on the air now?\n\nTV mode switches right away, even mid-show, and cable "
                "boxes follow within about a minute. What's on the air now moves to the Last tab, where you can "
                "restore it. The Future tab starts again empty.") != QMessageBox.Yes:
            return
        if not self._run_schedule_job("Putting the Future schedule on the air…", schedules.export_future):
            return
        self._after_swap("The Future schedule is on the air. Your previous schedule is on the Last tab.")

    def _restore_last(self) -> None:
        if not schedules.exists(LAST):
            return
        if QMessageBox.question(
                self, "Restore the Last schedule",
                "Put the Last schedule back on the air now?\n\nTV mode and the cable boxes switch to it right away. "
                "The schedule on the air now moves to the Last tab, so you can swap back.") != QMessageBox.Yes:
            return
        if not self._run_schedule_job("Restoring the Last schedule…", schedules.restore_last):
            return
        self._after_swap("The Last schedule is back on the air. The one it replaced is on the Last tab now.")

    def _after_swap(self, text: str) -> None:
        from .. import fs42

        try:
            fs42.reload()             # this window's own FS42 (upkeep, guide checks) follows the new folder
        except Exception as e:
            import logging

            logging.getLogger("getsome.gui").warning("couldn't reload FS42: %s", e)
        self._enter_mode(CURRENT)
        self._start_upkeep()          # a schedule built days ago is topped up now
        QMessageBox.information(self, paths.APP_NAME, text)

    # ---------------------------------------------------------------- actions
    def _new_channel(self) -> None:
        dlg = NewChannelDialog(self.channels, self)
        if dlg.exec() != QDialog.Accepted:
            return
        ch = dlg.result_channel()
        self.channels.append(ch)
        model.save(self.channels)
        self._refresh_list()
        self._show_channel(ch)
        self.editor._add_shows()          # show or movie picker, depending on the style
        self._name_new_channel(ch)
        if ch.has_content and QMessageBox.question(self, "Build now?", f"Build {ch.name} now so it goes on the air?") \
                == QMessageBox.Yes:
            self._build([ch])

    def _name_new_channel(self, ch: model.Channel) -> None:
        """Last step of "+ New channel": the name, suggested from the first show or film added."""
        from pathlib import Path

        from .dialogs import NameChannelDialog

        suggestion = ""
        if ch.shows:
            first = ch.shows[0]
            suggestion = first.title or Path(first.folder).name
        elif ch.movies:
            from .. import library

            m = library.lookup_movie(ch.movies[0])
            suggestion = m.title if m else Path(ch.movies[0]).stem
        dlg = NameChannelDialog(ch, self.channels, suggestion, self)
        dlg.exec()                       # closing it keeps the suggestion
        name = dlg.result_name() if dlg.result() == QDialog.Accepted else dlg.suggestion
        if model.find(self.channels, name) not in (None, ch):
            name = ch.name
        if name != ch.name:
            ch.name = name
            model.save(self.channels)
            self._refresh_list()
            self._show_channel(ch)

    def _delete(self) -> None:
        ch = self._current()
        if not ch:
            return
        if QMessageBox.question(self, "Delete channel",
                                f"Delete channel {ch.number} “{ch.name}”?\n\nYour video files are not touched.") \
                != QMessageBox.Yes:
            return
        if self.mode == CURRENT:
            builder.remove_channel(ch, self.channels)
        elif not self._remove_future_channel(ch):
            return
        self._refresh_list()
        self._show_channel(None)

    def _remove_future_channel(self, ch: model.Channel) -> bool:
        """A Future channel that was built is removed by FS42 too, in a child process (FS42 runs on one
        schedule per process); an unbuilt one is just taken off the list."""
        model.save(self.channels)
        if ch.built_hash:
            import subprocess

            from .workers import schedule_cmd

            cmd, env = schedule_cmd(FUTURE, "remove-channel", ch.name)
            r = subprocess.run(cmd, cwd=str(paths.APP_DIR.parent), env=env, capture_output=True, text=True)
            if r.returncode != 0:
                QMessageBox.warning(self, "Delete channel", "Couldn't delete it:\n" + (r.stdout + r.stderr)[-800:])
                return False
            self.channels = model.load()
        else:
            self.channels.remove(ch)
            model.save(self.channels)
            channel_writer.remove_conf(ch.name)     # (nothing was written for it, normally)
        return True

    def _build(self, chans: list[model.Channel | None]) -> None:
        chans = [c for c in chans if c is not None and c.has_content]
        if not chans:
            return
        if self.mode == LAST:
            return
        model.save(self.channels)          # a Future build reads the list from disk
        dlg = BuildDialog(chans, self.channels, self, schedule=self.mode)
        dlg.exec()
        self.channels = model.load()
        cur_names = [c.name for c in chans]
        self._refresh_list()
        self._show_channel(next((c for c in self.channels if c.name == cur_names[0]), None))

    def auto_create(self) -> None:
        from .autopop_dialog import AutoPopulateDialog

        dlg = AutoPopulateDialog(self.channels, self)
        if dlg.exec() != QDialog.Accepted or not dlg.created:
            return
        self.channels += dlg.created
        model.save(self.channels)
        self._refresh_list()
        self._show_channel(dlg.created[0])
        if dlg.build_now:
            self._build(dlg.created)
        else:
            QMessageBox.information(self, "Channels created",
                                    f"{len(dlg.created)} channels were added. They go on the air once they're "
                                    "built: press “Build all changed” when you're ready.")

    def _print_schedule(self) -> None:
        from .schedule_dialog import ScheduleDialog

        ScheduleDialog(self.channels, self._current(), self).exec()

    def delete_channels(self) -> None:
        from PySide6.QtWidgets import QProgressDialog

        from .. import cleanup
        from .dialogs import DeleteChannelsDialog

        if not self.channels:
            QMessageBox.information(self, "Mark for deletion", "There are no channels to delete.")
            return
        if self.tv_proc and self.tv_proc.poll() is None:
            QMessageBox.information(self, "Mark for deletion", "Close TV mode first, then try again.")
            return
        pick = DeleteChannelsDialog(self.channels, self)
        if pick.exec() != QDialog.Accepted or not pick.chosen():
            return
        chosen = pick.chosen()
        dlg = QProgressDialog("Deleting channels…", None, 0, len(chosen), self)
        dlg.setWindowTitle("Mark for deletion")
        dlg.setMinimumDuration(0)
        dlg.setWindowModality(Qt.WindowModal)

        def step(i, n, name):
            dlg.setMaximum(n)
            dlg.setValue(i)
            dlg.setLabelText(f"Deleting {name}…")
            QApplication.processEvents()

        try:
            n = cleanup.remove_channels(chosen, self.channels, step)
        finally:
            dlg.close()
        self.channels = model.load()
        self._refresh_list()
        self._show_channel(None)
        left = len(self.channels)
        QMessageBox.information(self, "Mark for deletion",
                                f"Deleted {n} channel{'s' if n != 1 else ''}. "
                                + (f"{left} channel{'s are' if left != 1 else ' is'} left." if left else
                                   "You're starting fresh: make new channels with “+ New channel” or "
                                   "“Auto-create channels…”."))

    def rebuild_all(self) -> None:
        chans = [c for c in self.channels if c.has_content]
        if not chans:
            QMessageBox.information(self, "Rebuild all channels", "There are no channels with shows or films yet.")
            return
        mins = max(1, len(chans))
        if QMessageBox.question(
                self, "Rebuild all channels",
                f"Rebuild all {len(chans)} channels now?\n\n"
                f"This picks up updates and changed settings (like commercials). It can take about "
                f"{mins} minute{'s' if mins != 1 else ''} (less if they were built before). "
                "Shows that play in order keep their place, and your media is never changed.") != QMessageBox.Yes:
            return
        self._build(chans)

    def recheck_files(self) -> None:
        from PySide6.QtWidgets import QProgressDialog

        from .. import recheck
        from .workers import RecheckWorker

        if not any(c.built_hash for c in self.channels):
            QMessageBox.information(self, "Recheck files", "There are no built channels to check yet.")
            return
        if self.tv_proc and self.tv_proc.poll() is None:
            QMessageBox.information(self, "Recheck files", "Close TV mode first, then try again.")
            return
        dlg = QProgressDialog("Rechecking the video files on your channels…", None, 0, 0, self)
        dlg.setWindowTitle("Recheck files")
        dlg.setMinimumDuration(0)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumWidth(460)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        out: dict = {}
        worker = RecheckWorker()

        def prog(i, n, name):
            dlg.setMaximum(n)
            dlg.setValue(i)
            dlg.setLabelText(f"Checking file {i} of {n}\n{name}")

        worker.progress.connect(prog)
        worker.done.connect(lambda rep: out.update(rep=rep))
        worker.failed.connect(lambda msg: out.update(err=msg))
        worker.finished.connect(dlg.close)
        worker.start()
        while worker.isRunning() or not out:      # (Escape only hides the window; keep it up until done)
            dlg.exec()
        worker.wait()
        if "err" in out or out.get("rep") is None:
            QMessageBox.warning(self, "Recheck files", out.get("err") or "The recheck didn't finish. "
                                "Is the drive with your shows plugged in?")
            return
        rep: recheck.Report = out["rep"]
        self.channels = model.load()          # film paths may have been updated
        self._refresh_list()
        if not rep.anything:
            QMessageBox.information(self, "Recheck files", "Every file matches what your channels know about it. "
                                    "Nothing to fix.")
            return
        text = recheck.summary(rep)
        if not rep.channels:
            QMessageBox.information(self, "Recheck files", text)
            return
        names = ", ".join(f"{c.number} {c.name}" for c in rep.channels[:8]) + (" …" if len(rep.channels) > 8 else "")
        if QMessageBox.question(
                self, "Recheck files",
                f"{text}\n\nRebuild the {len(rep.channels)} channel{'s' if len(rep.channels) != 1 else ''} that use "
                f"them now? ({names})\nIn-order shows keep their place.") != QMessageBox.Yes:
            QMessageBox.information(self, "Recheck files", "OK. The fixes are kept; they take effect the next time "
                                    "those channels are rebuilt (“Rebuild all channels…”).")
            return
        wanted = {c.name for c in rep.channels}
        self._build([c for c in self.channels if c.name in wanted])

    def _build_changed(self) -> None:
        self._build([c for c in self.channels if self._state(c)[0] in ("not built", "needs build")])

    def cleanup(self) -> None:
        from .dialogs import CleanupDialog

        cur = self._current()
        dlg = CleanupDialog(self.channels, self)
        dlg.exec()
        if dlg.changed:
            self._refresh_list()
            self._show_channel(cur if cur in self.channels else None)

    def _settings(self) -> None:
        if self.mode != CURRENT:            # Settings (and its maintenance buttons) belong to what's on the air
            model.save(self.channels)
            self._enter_mode(CURRENT)
        SettingsDialog(self).exec()
        self._refresh_list()
        self._select(self.list.currentRow())       # a special channel's panel shows the new settings

    def _watch(self) -> None:
        if self.tv_proc and self.tv_proc.poll() is None:
            return
        from .. import cablebox

        box = cablebox.config()
        if self.mode != CURRENT and not box:
            # TV mode plays the Current schedule, whatever tab is open
            if self.mode == FUTURE:
                model.save(self.channels)
            if not any(c.built_hash for c in schedules.load_channels(CURRENT)):
                QMessageBox.information(self, "Nothing on the air", "The current schedule has no built channels "
                                        "yet. Export the Future schedule, or build a channel on the Current tab.")
                return
            self._start_tv()
            return
        if box:
            # a cable box has no channels of its own: TV mode watches the head-end's
            try:
                cablebox.hello(box["host"], box.get("port"))
            except cablebox.Unreachable:
                QMessageBox.warning(self, "Can't reach the head-end",
                                    f"This computer is a cable box for {box.get('name')} ({box['host']}), but that "
                                    "computer isn't answering.\n\nMake sure it's switched on, on the same network, and "
                                    f"that {paths.in_settings('Head-end / Cable box')} → “The head-end” is ticked there.")
                return
            self._start_tv()
            return
        pending = [c for c in self.channels if self._state(c)[0] in ("not built", "needs build")]
        if pending:
            names = ", ".join(c.name for c in pending)
            r = QMessageBox.question(self, "Unbuilt changes",
                                     f"These channels have changes that aren't on the air yet:\n{names}\n\nBuild them first?",
                                     QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes:
                self._build(pending)
        if not any(c.built_hash for c in self.channels):
            QMessageBox.information(self, "Nothing on the air", "Build a channel first.")
            return
        self._start_tv()

    def _start_tv(self) -> None:
        env = dict(os.environ, GETSOME_FROM_SETUP="1")
        # TV mode's messages go to logs/tv.log (the last run's stays as tv.log.1), so a crash can be shown
        # here and looked at later, without a terminal
        log = paths.data_dir() / "logs" / "tv.log"
        out = subprocess.DEVNULL
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            if log.exists():
                log.replace(log.with_name("tv.log.1"))
            out = open(log, "wb")
        except OSError:
            pass
        self.tv_proc = subprocess.Popen([sys.executable, "-m", "getsome", "tv"], cwd=str(paths.APP_DIR.parent), env=env,
                                        stdout=out, stderr=subprocess.STDOUT)
        if out is not subprocess.DEVNULL:
            out.close()                  # the TV process has its own copy
        if not hasattr(self, "tv_timer"):
            from PySide6.QtCore import QTimer

            self.tv_timer = QTimer(self, interval=500, timeout=self._tv_check)
        self.tv_timer.start()

    def _tv_check(self) -> None:
        """TV mode's exit menu: "quit to setup" brings this window back, "quit to desktop" closes it."""
        if self.tv_proc is None or self.tv_proc.poll() is None:
            return
        self.tv_timer.stop()
        from ..tv import EXIT_TO_DESKTOP

        if self.tv_proc.returncode == EXIT_TO_DESKTOP:
            self.close()
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.tv_proc.returncode not in (0, -15):     # -15: closed by us (Settings restarts TV mode)
            self._tv_crashed(self.tv_proc.returncode)

    def _tv_crashed(self, rc: int) -> None:
        """TV mode closed on its own with an error: say so, with the last lines of its log."""
        log = paths.data_dir() / "logs" / "tv.log"
        try:
            lines = log.read_text(errors="replace").splitlines()
        except OSError:
            lines = []
        noise = ("ALSA lib", "pw.conf", "Cannot load libcuda")
        tail = "\n".join([l for l in lines if not l.startswith(noise)][-15:]) or "(it didn't say why)"
        box = QMessageBox(QMessageBox.Warning, "TV mode stopped",
                          "TV mode closed because of a problem (code {}).\n\nIts messages are saved in:\n{}\n\n"
                          "Send the details below (or that file) to get it fixed.".format(rc, log), parent=self)
        box.setDetailedText(tail)
        box.exec()

    def closeEvent(self, ev):
        if self.mode != LAST:
            model.save(self.channels)
        super().closeEvent(ev)


def run_setup() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    from .. import assets_gen

    assets_gen.start_music_background()
    app.setApplicationName(paths.APP_NAME)
    app.setDesktopFileName(paths.APP_SLUG)       # groups windows under the app-menu icon (Wayland app id)
    try:
        from PySide6.QtGui import QColor, QIcon

        from .. import desktop

        desktop.refresh_if_installed()
        if desktop.icon_file().exists():
            app.setWindowIcon(QIcon(str(desktop.icon_file())))
    except Exception:
        pass
    overlays.load_fonts()
    app.setStyleSheet(theme.STYLE)
    win = MainWindow()
    win.show()
    _steam_art_later()
    try:
        from .. import headend

        headend.ensure_current()            # a sharing service from before an update gets restarted
        headend.keep_running()              # ...and one that stopped is started again
        from .. import drives

        drives.ensure_mounted_in_background()   # the drives you use (e.g. RetroDECK's games) opened at start
    except Exception as e:
        import logging

        logging.getLogger("getsome.headend").warning("couldn't check the sharing service: %s", e)
    return app.exec()


def _steam_art_later() -> None:
    ""f"If {paths.APP_NAME} was added to Steam by hand, give its shortcut our artwork (once)."""
    from PySide6.QtCore import QTimer

    def go():
        try:
            from .. import steam_shortcut

            steam_shortcut.ensure_artwork()
        except Exception as e:      # never get in the way of starting up
            import logging

            logging.getLogger("getsome.steam_shortcut").warning("Steam artwork check failed: %s", e)

    QTimer.singleShot(3000, go)
