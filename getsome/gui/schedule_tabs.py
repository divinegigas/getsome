"""The setup window's special channels (rows in the channel list, their settings on the right) and the Last
tab's panel. Owner's request, 21 Dec: "all the special channels have selections in the scrolling menu to the
left with any relevant settings replacing the menu to the right".

Each special panel shows a section of a hidden SettingsDialog (the same controls as Settings), so the two
never drift apart. Saving writes only that section's settings: to settings.json for the Current schedule,
or to the Future schedule's own copy for On Demand and the live channels (schedules.save_specials).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import model, paths, schedules
from ..paths import CURRENT, FUTURE, LAST
from . import theme
from .dialogs import button, h2, hint

# scope: "schedule" = part of the schedule (exported with it, cable boxes take it from the head-end);
#        "headend" = cable boxes use the head-end's channel number, the rest is set on each box;
#        "box" = set on each cable box (owner, 21 Dec: VacuumTube, Steam and RetroDECK stay with the boxes)
SECTION_KEYS: dict[str, tuple[str, ...]] = {
    "ondemand": schedules.ONDEMAND_KEYS,
    "guide": ("guide_channel", "guide_music", "guide_preview", "guide_audio", "guide_preview_step",
              "guide_preview_seconds"),
    "music": ("music_folders", "music_channel", "music_visualizer"),
    "books": ("book_folders", "book_channel", "book_speed"),
    "vacuumtube": ("vacuumtube_channel",),
    "retrodeck": ("retrodeck_channel", "retrodeck_game_screen", "retrodeck_quit_hold"),
    "steam": ("steam_channel", "steam_game_screen"),
}

SCOPE_TEXT = {
    "schedule": "Part of the schedule: cable boxes take it from this computer, and the Future tab can change it "
                "for the next schedule.",
    "headend": "Cable boxes use this computer's channel number; the rest of these settings are set on each box.",
    "box": "Set on each cable box: every box chooses its own.",
}


def section_keys(section: str) -> tuple[str, ...]:
    if section == "news":
        return tuple(k for k in schedules.special_keys() if k.startswith("news_"))
    return SECTION_KEYS.get(section, ())


@dataclass
class Special:
    section: str          # SettingsDialog section shown on the right
    name: str
    number: int           # 0 = off
    scope: str
    detail: str = ""
    read_only: bool = False   # the Future tab lists the ones that aren't part of the schedule, unchangeable there

    @property
    def subtitle(self) -> str:
        where = {"schedule": "in the schedule", "headend": "built in", "box": "set on each box"}[self.scope]
        if self.read_only:                       # first, so it shows even when the row is cut short
            if self.detail.startswith("not shown"):
                return self.detail
            return "same on every schedule" + ("" if self.number else " · off")
        return f"{self.detail + ' · ' if self.detail else ''}{where}" + ("" if self.number else " · off")


def specials_for(which: str) -> list[Special]:
    """The special channels listed with a schedule's channels. The Future tab lists them all too, so its
    line-up reads complete (owner, 21 Dec), but only On Demand and the live channels belong to the schedule:
    the rest show Current's settings, read-only there, and an export never changes them. Last lists none."""
    from .. import newsfeed, settings

    if which == LAST or paths.XCABLE:          # XCable stays as it was unless the owner asks
        return []
    s = settings.load()
    s.update(schedules.specials(which))
    out: list[Special] = []
    rows = [("guide", "TV guide", "guide_channel", "headend", "what's on every channel"),
            ("music", "Music", "music_channel", "headend", "Music On Demand"),
            ("books", "Audiobooks", "book_channel", "headend", "")]
    if not paths.XCABLE:
        rows += [("vacuumtube", "VacuumTube", "vacuumtube_channel", "box", "YouTube on the TV"),
                 ("steam", "Steam", "steam_channel", "box", "Big Picture"),
                 ("retrodeck", "RetroDECK", "retrodeck_channel", "box", "retro games")]
    out += [Special(sec, name, int(s.get(key) or 0), scope, detail, read_only=which != CURRENT)
            for sec, name, key, scope, detail in rows]
    out.append(Special("ondemand", "On Demand", int(s.get("ondemand_channel") or 0), "schedule", "your whole library"))
    if not paths.XCABLE:
        live = [(f, n) for f, n in newsfeed.enabled(s)]
        for f, n in live:
            out.append(Special("news", f.name.split(" (")[0], n, "schedule", "live"))
        if not live:
            out.append(Special("news", "Live channels", 0, "schedule", "news and your own streams"))
    return out


class SpecialPanel(QFrame):
    """Right-hand pane for a special channel: its settings, Save (or, read-only on the Future tab, a way to
    the Current tab)."""
    saved = Signal()
    open_current = Signal(str)          # section: show this special channel on the Current tab

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        head = QHBoxLayout()
        self.title = theme.NeonLabel(" ", "text", 30, theme.CYAN)
        head.addWidget(self.title)
        head.addStretch(1)
        lay.addLayout(head)
        self.scope = hint("")
        lay.addWidget(self.scope)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setObjectName("settingsScroll")
        self.scroll.setStyleSheet("QScrollArea#settingsScroll, QWidget#settingsBody { background: transparent; }")
        self.scroll.viewport().setAutoFillBackground(False)
        lay.addWidget(self.scroll, 1)
        row = QHBoxLayout()
        self.status = hint("")
        row.addWidget(self.status, 1)
        self.current_btn = button("Change it on the Current tab")
        self.current_btn.clicked.connect(lambda: self.open_current.emit(self.special.section if self.special else ""))
        row.addWidget(self.current_btn)
        self.save_btn = button("Save", "primary")
        self.save_btn.clicked.connect(self._save)
        row.addWidget(self.save_btn)
        lay.addLayout(row)
        self._dlg = None
        self.which = CURRENT
        self.special: Special | None = None

    def load(self, which: str, sp: Special) -> None:
        from .. import cablebox, settings
        from .dialogs import SettingsDialog

        self.which, self.special = which, sp
        self.title.setText_(f"{sp.number}  {sp.name}".upper() if sp.number else f"{sp.name}  (off)".upper())
        note = SCOPE_TEXT[sp.scope]
        box = cablebox.config()
        if box and sp.scope in ("schedule", "headend"):
            note += f" This computer is a cable box: while it's connected, {box.get('name')}'s settings are used."
        if which == FUTURE and sp.read_only:
            note = ("The same on every schedule: exporting the Future schedule doesn't change it. Change it on the "
                    "Current tab" + (", or on each cable box." if sp.scope == "box" else "."))
        elif which == FUTURE:
            note = ("Part of the Future schedule: these go on the air when you export it. "
                    "Cable boxes take them from this computer.")
        self.scope.setText(note)
        values = settings.load()
        values.update(schedules.specials(which))
        if self._dlg is not None:
            self._dlg.deleteLater()
        self._dlg = SettingsDialog(self.window(), values=values, store=self._store)
        self._dlg.hide()
        body = QWidget()
        body.setObjectName("settingsBody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 8, 0)
        section = self._dlg._sections[sp.section]
        section.setEnabled(not sp.read_only)          # shown, greyed: what the Future schedule will have
        bl.addWidget(section)
        bl.addStretch(1)
        old = self.scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.scroll.setWidget(body)
        self.status.setText("")
        self.save_btn.setVisible(not sp.read_only)
        self.current_btn.setVisible(sp.read_only)

    def _store(self, values: dict) -> None:
        from .. import settings

        if self.special is None or self.special.read_only:
            return                      # never written from the Future tab
        keys = section_keys(self.special.section)
        part = {k: values[k] for k in keys if k in values}
        if self.which == CURRENT:
            s = settings.load()
            s.update(part)
            settings.save(s)
        else:
            schedules.save_specials(self.which, part)

    def _save(self) -> None:
        if self._dlg is None or (self.special and self.special.read_only):
            return
        self._dlg._save_settings()
        self.status.setText("Saved." + (" TV mode uses it the next time it starts." if self.which == CURRENT
                                        else " It goes on the air with the Future schedule."))
        self.saved.emit()


class LastPanel(QFrame):
    """The Last tab: the schedule the last export replaced, and Restore."""
    restore = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.addWidget(h2("Last schedule"))
        self.when = hint("")
        lay.addWidget(self.when)
        self.detail_title = h2("")
        lay.addWidget(self.detail_title)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.detail)
        lay.addStretch(1)
        self.restore_btn = button("Restore the Last schedule…", "primary")
        self.restore_btn.clicked.connect(self.restore.emit)
        lay.addWidget(self.restore_btn, 0, Qt.AlignLeft)
        lay.addWidget(hint("Restoring puts this schedule back on the air right away. The one on the air now "
                           "moves here, so you can swap back the same way."))

    def load(self, ch: model.Channel | None, count: int) -> None:
        inf = schedules.info(LAST)
        if not schedules.exists(LAST):
            self.when.setText("Nothing here yet. When you export a Future schedule, the one it replaces is kept "
                              "here as a restart point.")
            self.restore_btn.setEnabled(False)
        else:
            when = dt.datetime.fromtimestamp(inf["when"]).strftime("%a %d %b, %I:%M %p").replace(" 0", " ") \
                if inf.get("when") else "earlier"
            how = "restored the one before it" if inf.get("how") == "restore" else "exported the Future schedule"
            self.when.setText(f"On the air until {when}, when you {how}. {count} channel"
                              f"{'s' if count != 1 else ''}.")
            self.restore_btn.setEnabled(True)
        if ch is None:
            self.detail_title.setText("")
            self.detail.setText("")
            return
        self.detail_title.setText(f"{ch.number}  {ch.name}")
        self.detail.setText(f"{ch.content_text}\n{ch.schedule_text}")
