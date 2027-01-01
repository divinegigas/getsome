"""Settings → Head-end / Cable box (owner, 31 Dec: "the head unit/cable box should have its own tab. And in that
tab either having head unit or cable box ticked should show different information").

Three choices for this computer: just this computer, a head-end (shares its channels, headend.py) or a cable
box (watches a head-end's channels, cablebox.py). Each shows its own page:
  head-end:  sharing status, Wi-Fi power saving, and every paired cable box with a green / purple (On Demand,
             Music, Audiobooks) / red dot, the channel it's on now and the version it runs (from the sharing
             service's /api/boxes, this computer only; boxes check in every 30 s from TV mode on their own
             thread; the service keeps that in memory, never a history)
  cable box: the head-end with its dot, what it's doing (building channels, topping up schedules, updating,
             restarting with new channels) and its version, from the box's own report (cablebox.report)
The pages refresh every few seconds while the tab is showing, on a worker thread (a slow head-end never
freezes the window).
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QMessageBox, QRadioButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..brand import restyle
from .. import cablebox, headend, paths, settings
from .dialogs import button, h2, hint

GREEN, RED, AMBER, PURPLE = "#39ff88", "#ff3b5c", "#ffb000", "#b46bff"
LIVE_SECONDS = 95          # a box heard from this recently is "on" (it checks in every 30 s while TV mode is open)
# screens that aren't a channel: the box is on, in its own library (owner, 1 Jan: "maybe it could be purple")
LIBRARY_SCREENS = ("On Demand", "Music", "Audiobooks")
REFRESH_MS = 5000

JUST, HEAD, BOX = 0, 1, 2


def short_version(v: str | None) -> str:
    """"d7d9c0c" for a git commit, "v2026.12.30" for an AppImage release; "" if unknown."""
    v = (v or "").strip()
    if len(v) == 40 and all(c in "0123456789abcdef" for c in v):
        return v[:7]
    return v


def version_text(theirs: str | None, mine: str, fix: str = "update the older one with Check for updates"
                 ) -> tuple[str, bool]:
    """("Version v2026.12.30, the same as this computer", same?) for a box or head-end's version."""
    t, m = short_version(theirs), short_version(mine)
    if not t:
        return "Version unknown (it needs this update to say)", False
    if t == m:
        return f"Version {t}, the same as this computer", True
    return f"Version {t}, not the same as this computer ({m}): {fix}", False


def ago_text(secs: float | None) -> str:
    if secs is None:
        return "not heard from since sharing last started"
    secs = int(secs)
    if secs < 90:
        return "heard from just now"
    if secs < 3600:
        return f"last heard from {secs // 60} min ago"
    if secs < 86400:
        h = secs // 3600
        return f"last heard from {h} hour{'s' if h != 1 else ''} ago"
    d = secs // 86400
    return f"last heard from {d} day{'s' if d != 1 else ''} ago"


def box_line(b: dict) -> tuple[str, str]:
    """(dot colour, what a paired box is doing) from one row of headend's box_status()."""
    ago = b.get("ago")
    live = ago is not None and ago < LIVE_SECONDS
    if not live:
        return RED, f"Off or not connected: {ago_text(ago)}"
    where = b.get("where")
    screen = b.get("screen") or ""
    if where == "tv" and screen in LIBRARY_SCREENS:
        return PURPLE, f"In {screen}" + (f" (from channel {b['channel']})" if b.get("channel") is not None else "")
    if where == "tv" and b.get("channel") is not None:
        on = f"Watching channel {b['channel']}" + (f" · {b['channel_name']}" if b.get("channel_name") else "")
        if screen and screen not in (b.get("channel_name") or ""):
            on += f" ({screen})"
        return GREEN, on
    if where == "setup":
        return GREEN, "On: its setup window is open"
    if where == "off":
        return GREEN, "On: TV mode closed"
    if b.get("version"):                  # it has checked in with this version, just not lately with a channel
        return GREEN, "On"
    return GREEN, "On (update it to see its channel)"


def update_text(b: dict) -> str:
    """A box's update, for its row: asked for and not yet picked up, or what the box says it's doing."""
    if b.get("update_asked"):
        return ("Update asked for: the box starts it within 30 seconds while TV mode is on, or when TV mode "
                "next starts there")
    u = b.get("update") or ""
    if not u:
        return ""
    if b.get("where") == "tv" and u.startswith("restarting"):
        return ""                      # it came back up (TV mode reports again): the version line says the rest
    return f"Update: {u}"


def head_line(status: dict | None, error: str = "") -> tuple[str, str]:
    """(dot colour, what the head-end is doing) from its status (head_status()); None = not answering."""
    if status is None:
        return RED, "Not answering" + (f" ({error})" if error else "") + ": is it switched on, with sharing ticked?"
    if status.get("restarting"):
        return AMBER, "Restarting with the new channels (boxes catch up in a moment)"
    if status.get("doing"):
        return AMBER, status["doing"]
    n = status.get("channels")
    shared = f"Sharing {n} channel{'s' if n != 1 else ''}" if isinstance(n, int) else "Sharing"
    return GREEN, f"{shared} · nothing else going on"


def dot(colour: str) -> QLabel:
    d = QLabel("●")
    d.setFixedWidth(22)
    d.setAlignment(Qt.AlignCenter)
    d.setStyleSheet(f"color: {colour}; font-size: 20px;")
    return d


def set_dot(d: QLabel, colour: str) -> None:
    d.setStyleSheet(f"color: {colour}; font-size: 20px;")


class _Bridge(QObject):
    got = Signal(object)


class HeadendSection(QWidget):
    """The tab's contents. dlg: the SettingsDialog (its .s gets the cable-box settings, so Save keeps them)."""

    def __init__(self, dlg):
        super().__init__()
        self.setObjectName("settingsBody")
        self.dlg = dlg
        self._busy = False
        self._bridge = _Bridge()
        self._bridge.got.connect(self._show)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(h2("This computer is"))
        self.group = QButtonGroup(self)
        self.radios = []
        row = QHBoxLayout()
        for i, label in ((JUST, "Just this computer"), (HEAD, "The head-end"), (BOX, "A cable box")):
            r = QRadioButton(label)
            self.group.addButton(r, i)
            self.radios.append(r)
            row.addWidget(r)
        row.addStretch(1)
        lay.addLayout(row)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._just_page())
        self.stack.addWidget(self._head_page())
        self.stack.addWidget(self._box_page())
        lay.addWidget(self.stack)
        self.stack.currentChanged.connect(self._fit_stack)
        lay.addWidget(hint("Home network only: nothing goes on the internet. Only paired cable boxes can watch, and "
                           "they can only reach the files your channels use. A box's channel is shown only while "
                           "it's on: nothing is kept about what was watched."))
        self._mode = self._current_mode()
        self.radios[self._mode].setChecked(True)
        self.stack.setCurrentIndex(self._mode)
        self._fit_stack()
        self.group.idClicked.connect(self._choose)
        # live status only while the tab is on screen (the setup window also builds hidden copies of Settings)
        self.timer = QTimer(self, interval=REFRESH_MS, timeout=self.refresh)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.timer.start()
        self.refresh()

    def hideEvent(self, ev):
        self.timer.stop()
        super().hideEvent(ev)

    # ------------------------------------------------------------------ which kind of computer
    @staticmethod
    def _current_mode() -> int:
        if cablebox.config():
            return BOX
        return HEAD if headend.enabled() else JUST

    def _choose(self, mode: int) -> None:
        old = self._current_mode()
        if mode == old:
            self._set(old)
            return
        ok = True
        if mode == HEAD:
            if old == BOX:
                ok = self._ask("Share this computer's channels",
                               f"Stop being a cable box for {cablebox.config().get('name')} and share this "
                               "computer's own channels instead?")
                if ok:
                    cablebox.unpair()
            if ok:
                headend.enable()
        elif mode == BOX:
            if old == HEAD:
                n = len(headend.paired_boxes())
                ok = self._ask("Make this computer a cable box",
                               "This computer stops sharing its channels"
                               + (f" (its {n} paired cable box{'es' if n != 1 else ''} lose them)" if n else "")
                               + " and watches another computer's channels instead. Go on?")
            if ok:
                from .network_dialogs import ConnectDialog

                ConnectDialog(self.dlg).exec()
                ok = bool(cablebox.config())          # paired: Connect saved the head-end
                if ok and old == HEAD:
                    headend.disable()
        else:
            if old == HEAD:
                ok = self._ask("Stop sharing", "Stop sharing this computer's channels? Paired cable boxes stay "
                                               "paired and can watch again when you share again.")
                if ok:
                    headend.disable()
            elif old == BOX:
                ok = self._ask("Stop being a cable box", "Go back to this computer's own channels?")
                if ok:
                    cablebox.unpair()
        self._set(self._current_mode())
        if ok and mode == HEAD:
            QTimer.singleShot(2500, self.refresh)

    def _ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self.dlg, title, text) == QMessageBox.Yes

    def _set(self, mode: int) -> None:
        self._mode = mode
        self.group.blockSignals(True)
        self.radios[mode].setChecked(True)
        self.group.blockSignals(False)
        self.stack.setCurrentIndex(mode)
        self.dlg.s["cable_box"] = settings.load().get("cable_box") or {}   # Save mustn't undo this
        self.refresh()

    def _fit_stack(self, _i: int = 0) -> None:
        """The stack takes the height of the page showing, not of the tallest one."""
        from PySide6.QtWidgets import QSizePolicy

        for i in range(self.stack.count()):
            pol = QSizePolicy.Preferred if i == self.stack.currentIndex() else QSizePolicy.Ignored
            self.stack.widget(i).setSizePolicy(QSizePolicy.Preferred, pol)
        self.stack.adjustSize()

    # ------------------------------------------------------------------ pages
    def _just_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.addWidget(hint("This computer plays its own channels and doesn't share them. Pick “The head-end” to "
                           "let the other computers in the house watch these channels with no library of their "
                           "own, or “A cable box” to watch another computer's channels here."))
        return w

    def _head_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 4)
        row = QHBoxLayout()
        self.head_dot = dot(RED)
        row.addWidget(self.head_dot, 0, Qt.AlignTop)
        col = QVBoxLayout()
        self.head_state = QLabel("")
        self.head_state.setWordWrap(True)
        col.addWidget(self.head_state)
        self.head_where = QLabel("")
        self.head_where.setObjectName("dim")
        self.head_where.setWordWrap(True)
        self.head_where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.head_where)
        row.addLayout(col, 1)
        self.restart_btn = button("Start sharing again")
        self.restart_btn.clicked.connect(self._restart_sharing)
        row.addWidget(self.restart_btn, 0, Qt.AlignTop)
        lay.addLayout(row)

        # the head-end's Wi-Fi (wifi.py): power saving lets boxes lose this computer while it's idle
        wrow = QHBoxLayout()
        self.wifi_label = QLabel("")
        self.wifi_label.setObjectName("dim")
        self.wifi_label.setWordWrap(True)
        wrow.addWidget(self.wifi_label, 1)
        self.wifi_btn = button("Keep Wi-Fi awake")
        self.wifi_btn.clicked.connect(self._keep_wifi_awake)
        wrow.addWidget(self.wifi_btn)
        lay.addLayout(wrow)
        self._wifi: dict = {}
        self._wifi_checked = 0.0
        self._last_rows: list[dict] = []

        lay.addWidget(h2("Cable boxes"))
        self.box_rows = QVBoxLayout()
        self.box_rows.setSpacing(6)
        lay.addLayout(self.box_rows)
        row = QHBoxLayout()
        self.pair_btn = button("Pair a cable box…")
        self.pair_btn.clicked.connect(self._pair)
        row.addWidget(self.pair_btn)
        self.update_all_btn = button("Update all boxes")
        self.update_all_btn.setToolTip("Each box checks for the newest version itself and installs it\n"
                                       "(the same as Check for updates on that box)")
        self.update_all_btn.clicked.connect(lambda: self._update(None))
        row.addWidget(self.update_all_btn)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _box_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.addWidget(h2("The head-end"))
        frame, inner = self._frame()
        self.hd_dot = dot(RED)
        inner.addWidget(self.hd_dot, 0, Qt.AlignTop)
        col = QVBoxLayout()
        self.hd_name = QLabel("")
        col.addWidget(self.hd_name)
        self.hd_state = QLabel("")
        self.hd_state.setWordWrap(True)
        col.addWidget(self.hd_state)
        self.hd_version = QLabel("")
        self.hd_version.setObjectName("dim")
        self.hd_version.setWordWrap(True)
        col.addWidget(self.hd_version)
        inner.addLayout(col, 1)
        lay.addWidget(frame)
        self.box_me = QLabel("")
        self.box_me.setObjectName("dim")
        self.box_me.setWordWrap(True)
        lay.addWidget(self.box_me)
        row = QHBoxLayout()
        other = button("Connect to another head-end…")
        other.clicked.connect(self._connect_other)
        row.addWidget(other)
        stop = button("Stop being a cable box")
        stop.clicked.connect(lambda: self._choose(JUST))
        row.addWidget(stop)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    @staticmethod
    def _frame() -> tuple[QFrame, QHBoxLayout]:
        f = QFrame()
        f.setObjectName("boxRow")
        f.setStyleSheet(restyle("QFrame#boxRow { border: 1px solid rgba(123, 44, 255, 0.55); border-radius: 6px; }"
                                "QFrame#boxRow QLabel { border: none; }"))
        inner = QHBoxLayout(f)
        inner.setContentsMargins(8, 6, 8, 6)
        return f, inner

    # ------------------------------------------------------------------ actions
    def _restart_sharing(self) -> None:
        headend.disable_process_only()
        headend.enable()
        self.head_state.setText("Starting…")
        QTimer.singleShot(4000, self.refresh)

    def _pair(self) -> None:
        from .network_dialogs import PairCodeDialog

        PairCodeDialog(self.dlg).exec()
        self.refresh()

    def _update(self, box_id: str | None, name: str = "") -> None:
        """Ask one box (or all) to update itself. The box runs its own Check for updates (newest release,
        checksum checked) and restarts TV mode on the same channel; it waits while an app, On Demand or Music
        is open. The head-end only passes the request on."""
        ids = [box_id] if box_id else [b["id"] for b in self._last_rows]
        if not ids:
            return
        who = f"“{name}”" if box_id else "every paired cable box"
        if not self._ask("Update cable boxes",
                         f"Ask {who} to update to the newest {paths.APP_NAME}?\n\nA box that's watching TV "
                         "downloads it in the background, then restarts on the same channel (a few seconds of "
                         "static). It waits while an app, On Demand or Music is open. A box that's off or not in "
                         "TV mode updates when TV mode next starts there."):
            return
        n = headend.ask_boxes_to_update(ids)
        if not n:
            QMessageBox.information(self.dlg, "Update cable boxes", "The sharing service didn't answer. Try again "
                                    "in a moment.")
        self.refresh()

    def _forget(self, box_id: str, name: str) -> None:
        if self._ask("Forget this cable box", f"Disconnect “{name}”? It needs a new pairing code to watch again."):
            headend.forget_box(box_id)
            self.refresh()

    def _connect_other(self) -> None:
        from .network_dialogs import ConnectDialog

        ConnectDialog(self.dlg).exec()
        self._set(self._current_mode())

    def _keep_wifi_awake(self) -> None:
        from .. import wifi

        self.wifi_btn.setEnabled(False)
        self.wifi_label.setText("Switching Wi-Fi power saving off… (enter your password if asked)")
        result: list = []
        threading.Thread(target=lambda: result.append(wifi.keep_awake(dict(self._wifi))), daemon=True).start()

        def wait():
            if not result:
                QTimer.singleShot(300, wait)
                return
            ok, msg = result[0]
            self._wifi_checked = 0.0
            if ok:
                QTimer.singleShot(8000, self.refresh)     # after the reconnect: hides the row when it took
            else:
                self.wifi_btn.setEnabled(True)
            QMessageBox.information(self.dlg, "Keep Wi-Fi awake", msg)
            self.wifi_label.setText(msg)
        QTimer.singleShot(300, wait)

    # ------------------------------------------------------------------ live status
    def refresh(self) -> None:
        if self._busy or not self.isVisible():
            return
        mode = self._mode
        if mode == JUST:
            return
        self._busy = True
        conf = cablebox.config() if mode == BOX else {}
        check_wifi = mode == HEAD and time.monotonic() - self._wifi_checked > 60

        def work():
            out = {"mode": mode}
            try:
                if mode == HEAD:
                    out["on"] = headend.enabled()
                    out["running"] = headend.running()
                    out["live"] = headend.live_status() if out["running"] else None
                    out["paired"] = headend.paired_boxes()
                    out["error"] = headend.last_error() if out["on"] and not out["running"] else ""
                    out["addresses"] = headend.addresses()
                    out["tailscale"] = headend.tailscale()
                    if check_wifi:
                        from .. import wifi

                        out["wifi"] = wifi.active() if out["on"] else {}
                    if out["live"] is None:          # sharing off or an older service: this computer's own view
                        from .. import activity

                        out["activity"] = activity.current()
                elif conf:
                    out["conf"] = conf
                    try:
                        out["head"] = cablebox.report("setup", conf=conf, timeout=4)
                    except cablebox.Unreachable as e:
                        if "unknown call" in str(e):       # an older head-end: it answers, but can't say more
                            try:
                                out["hello"] = cablebox.hello(conf["host"], conf.get("port"))
                            except cablebox.Unreachable as e2:
                                out["error"] = str(e2)
                        else:
                            out["error"] = str(e)
            except Exception as e:                         # never let a status check break Settings
                out["error"] = str(e)
            self._bridge.got.emit(out)

        threading.Thread(target=work, name="headend-tab", daemon=True).start()

    def _show(self, out: dict) -> None:
        self._busy = False
        if out.get("mode") != self._mode:
            return
        try:
            if self._mode == HEAD:
                self._show_head(out)
            elif self._mode == BOX:
                self._show_box(out)
        except RuntimeError:                               # the dialog closed meanwhile
            pass

    def _show_head(self, out: dict) -> None:
        from .. import activity

        mine = cablebox.my_version()
        on, up, live = out.get("on"), out.get("running"), out.get("live")
        self.restart_btn.setVisible(bool(on and not up))
        self.pair_btn.setEnabled(bool(on and up))
        if on and not up:
            set_dot(self.head_dot, RED)
            err = out.get("error")
            self.head_state.setText("Sharing is ticked, but the sharing service isn't running."
                                    + (f" Last problem: {err}" if err else "") + " Press “Start sharing again”.")
        else:
            colour, text = head_line(live.get("head") if live else
                                     {"doing": activity.describe(out.get("activity") or {})})
            set_dot(self.head_dot, colour)
            self.head_state.setText("This computer: " + text[0].lower() + text[1:])
        where = ", ".join(out.get("addresses") or []) or "this computer"
        ts = out.get("tailscale")
        away = (f" Away from home (Tailscale): {ts['ip']}." if ts else
                " To watch away from home, install Tailscale on this computer and the cable box.")
        self.head_where.setText(f"Sharing from {where}.{away} This computer runs version "
                                f"{short_version(mine) or 'unknown'}.")
        if "wifi" in out:
            self._wifi = out["wifi"] or {}
            self._wifi_checked = time.monotonic()
        show = bool(self._wifi) and self._wifi.get("powersave") == "on"
        self.wifi_label.setVisible(show)
        self.wifi_btn.setVisible(show)
        if show and self.wifi_btn.isEnabled():
            self.wifi_label.setText("This computer is on Wi-Fi with power saving on. While it's idle the Wi-Fi can "
                                    "doze, and the cable boxes lose it until someone uses this computer. Press "
                                    "“Keep Wi-Fi awake” to fix that for good (may ask for your password; the "
                                    "Wi-Fi reconnects once, for a few seconds).")
        # the boxes: from the running service; with sharing off, just the paired list
        rows = live["boxes"] if live else [{"id": headend.token_hash(t), "name": v.get("name", "cable box"),
                                            "ago": None} for t, v in (out.get("paired") or {}).items()]
        self._last_rows = rows if live else []
        self.update_all_btn.setVisible(bool(live and rows))
        while self.box_rows.count():
            it = self.box_rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not rows:
            self.box_rows.addWidget(hint("No cable boxes paired yet. Press “Pair a cable box…” and type the code "
                                         "on the other computer."))
            return
        for b in sorted(rows, key=lambda b: (b.get("ago") is None, b.get("ago") or 0, b.get("name", ""))):
            frame, inner = self._frame()
            colour, text = box_line(b) if live else (RED, "Its status shows once the sharing service is running "
                                                          "this version (it restarts by itself after an update)")
            inner.addWidget(dot(colour), 0, Qt.AlignTop)
            col = QVBoxLayout()
            name = QLabel(b.get("name") or "cable box")
            f = name.font()
            f.setBold(True)
            name.setFont(f)
            col.addWidget(name)
            state = QLabel(text)
            state.setWordWrap(True)
            col.addWidget(state)
            if live and (b.get("version") or b.get("ago") is not None):
                v = QLabel(version_text(b.get("version"), mine, "press Update to bring it up to date")[0])
                v.setObjectName("dim")
                v.setWordWrap(True)
                col.addWidget(v)
            upd = update_text(b) if live else ""
            if upd:
                u = QLabel(upd)
                u.setWordWrap(True)
                u.setStyleSheet(f"color: {AMBER};")
                col.addWidget(u)
            inner.addLayout(col, 1)
            if live:
                ub = button("Update")
                ub.setToolTip("Ask this box to install the newest version (it restarts TV mode on the same channel)")
                ub.clicked.connect(lambda _=False, i=b["id"], n=b.get("name", ""): self._update(i, n))
                inner.addWidget(ub, 0, Qt.AlignTop)
            forget = button("Forget")
            forget.clicked.connect(lambda _=False, i=b["id"], n=b.get("name", ""): self._forget(i, n))
            inner.addWidget(forget, 0, Qt.AlignTop)
            self.box_rows.addWidget(frame)

    def _show_box(self, out: dict) -> None:
        conf = out.get("conf") or cablebox.config()
        mine = cablebox.my_version()
        self.hd_name.setText(f"{conf.get('name', 'head-end')}  ({conf.get('host', '')})" if conf else "")
        f = self.hd_name.font()
        f.setBold(True)
        self.hd_name.setFont(f)
        if "head" in out:
            st = out["head"]
            colour, text = head_line(st)
            self.hd_version.setText(version_text(st.get("version"), mine)[0])
        elif "hello" in out:
            colour, text = GREEN, "Sharing (update the head-end to see what it's doing)"
            self.hd_version.setText(version_text("", mine)[0])
        else:
            colour, text = head_line(None, out.get("error", ""))
            self.hd_version.setText("")
        set_dot(self.hd_dot, colour)
        self.hd_state.setText(text)
        self.box_me.setText(f"This cable box: version {short_version(mine) or 'unknown'}. Watch TV shows the head-end's "
                            "channels; this computer's own channels and libraries aren't used.")


def add_headend_section(dlg, lay) -> HeadendSection:
    sec = HeadendSection(dlg)
    lay.addWidget(sec)
    dlg.headend_section = sec
    return sec
