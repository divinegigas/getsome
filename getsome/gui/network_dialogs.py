"""The pairing dialogs of Settings → Head-end / Cable box (the tab itself is headend_tab.py), and Settings →
Remote control. See headend.py and cablebox.py."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QVBoxLayout)

from .. import paths  # noqa: E402
from .. import cablebox, headend
from .dialogs import button, h2, hint


class PairCodeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Pair a cable box")
        lay = QVBoxLayout(self)
        lay.addWidget(h2("Pairing code"))
        code = headend.new_pair_code()
        big = QLabel(f"{code[:3]} {code[3:]}")
        f = big.font()
        f.setPointSize(40)
        f.setBold(True)
        big.setFont(f)
        big.setAlignment(Qt.AlignCenter)
        big.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(big)
        lay.addWidget(hint(f"On the other computer: open {paths.APP_NAME} → {paths.in_settings('Head-end / Cable box')} → "
                           "tick “A cable box”, pick this computer and type this code. "
                           f"It works for {headend.PAIR_MINUTES} minutes."))
        ts = headend.tailscale()
        if ts:
            home = ", ".join(headend.addresses()) or "this computer"
            addr = QLabel(f"At home only:  {home}\nAt home and away (Tailscale):  {ts['ip']}"
                          + (f"  or  {ts['name']}" if ts["name"] else ""))
            addr.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(addr)
            lay.addWidget(hint("To watch away from home, pick the Tailscale address on the cable box (or type "
                               "it), with Tailscale switched on there. It works at home too."))
        ok = button("Done", "primary")
        ok.clicked.connect(self.accept)
        lay.addWidget(ok, 0, Qt.AlignRight)

    def done(self, r):
        headend.close_pairing()
        super().done(r)


class ConnectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Connect to a head-end")
        self.resize(520, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(h2("Connect to a head-end"))
        lay.addWidget(hint("Head-ends found on your home network. Not there? Make sure “The head-end” is ticked "
                           "on the other computer, or type its address below."))
        self.found = QListWidget()
        self.found.itemClicked.connect(lambda it: self.addr.setText(it.data(Qt.UserRole)))
        lay.addWidget(self.found, 1)
        search = button("Search again")
        search.clicked.connect(self._search)
        lay.addWidget(search, 0, Qt.AlignLeft)
        row = QHBoxLayout()
        row.addWidget(QLabel("Address"))
        self.addr = QLineEdit()
        self.addr.setPlaceholderText("e.g. 192.168.1.20, or 100.x.y.z (Tailscale)")
        row.addWidget(self.addr, 1)
        row.addWidget(QLabel("Code"))
        self.code = QLineEdit()
        self.code.setPlaceholderText("6 digits")
        self.code.setMaxLength(7)
        row.addWidget(self.code)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        go = button("Connect", "primary")
        go.clicked.connect(self._connect)
        row.addWidget(cancel)
        row.addWidget(go)
        lay.addLayout(row)
        QTimer.singleShot(100, self._search)

    def _search(self):
        self.found.clear()
        self.found.addItem("Searching…")
        QTimer.singleShot(50, self._do_search)

    def _do_search(self):
        found = cablebox.discover()
        self.found.clear()
        for h in found:
            it = QListWidgetItem(f"{h.get('name', h['host'])}   ({h['host']})"
                                 + ("   · ready to pair" if h.get("pairing") else ""))
            it.setData(Qt.UserRole, h["host"])
            self.found.addItem(it)
            if h.get("tailscale") and h["tailscale"] != h["host"]:
                it = QListWidgetItem(f"{h.get('name', h['host'])}   ({h['tailscale']})   · Tailscale: home and away")
                it.setData(Qt.UserRole, h["tailscale"])
                self.found.addItem(it)
        if not found:
            self.found.addItem("No head-end found yet.")
            self.found.item(0).setFlags(Qt.NoItemFlags)
        elif len(found) == 1:
            self.addr.setText(found[0]["host"])

    def _connect(self):
        host = self.addr.text().strip()
        host, _, port = host.partition(":")
        code = self.code.text().replace(" ", "").strip()
        if not host or len(code) != 6 or not code.isdigit():
            QMessageBox.information(self, "Connect", "Pick or type the head-end's address, and type the 6-digit "
                                    f"code it shows ({paths.in_settings('Head-end / Cable box')} → Pair a cable box…).")
            return
        try:
            conf = cablebox.pair(host, code, int(port) if port else None)
        except cablebox.Unreachable as e:
            QMessageBox.warning(self, "Connect", f"That didn't work: {e}\n\nCheck the code (it lasts "
                                f"{headend.PAIR_MINUTES} minutes) and that both computers are on the same network.")
            return
        QMessageBox.information(self, "Connected", f"This computer is now a cable box for {conf['name']}. "
                                "Press Watch TV to see its channels.")
        self.accept()


# ------------------------------------------------------------------ Settings → Remote control

def add_remote_section(dlg, lay) -> None:
    import os

    from .. import remote_helper

    lay.addWidget(h2("Remote control"))
    row = QHBoxLayout()
    label = QLabel("")
    label.setObjectName("dim")
    label.setWordWrap(True)
    row.addWidget(label, 1)
    fix = button("Fix the OK button…")
    undo = button("Remove the fix")
    row.addWidget(fix)
    row.addWidget(undo)
    lay.addLayout(row)

    def refresh():
        on = os.path.exists(remote_helper.RULE)
        label.setText("The remote's OK button is set to work as Enter everywhere, including Steam Game Mode."
                      if on else "Does your remote's OK button do nothing in Steam Game Mode (or in the "
                      "compatibility window)? This makes it work there. Needs your password once.")
        undo.setVisible(on)

    fix.clicked.connect(lambda: (RemoteFixDialog("install", dlg).exec(), refresh()))
    undo.clicked.connect(lambda: (RemoteFixDialog("remove", dlg).exec(), refresh()))
    refresh()


class RemoteFixDialog(QDialog):
    """Runs remote_helper.py as root through pkexec and shows what it says."""

    def __init__(self, what: str, parent=None):
        import shutil
        import sys
        from pathlib import Path

        from PySide6.QtCore import QProcess

        super().__init__(parent)
        self.setWindowTitle("Remote control")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.addWidget(h2("Fix the OK button" if what == "install" else "Remove the fix"))
        self.msg = QLabel("Enter your password when asked…")
        self.msg.setWordWrap(True)
        f = self.msg.font()
        f.setPointSize(f.pointSize() + 3)
        self.msg.setFont(f)
        lay.addWidget(self.msg)
        self.close_btn = button("Close")
        self.close_btn.clicked.connect(self.accept)
        lay.addWidget(self.close_btn, 0, Qt.AlignRight)
        helper = Path(__file__).resolve().parent.parent / "remote_helper.py"
        py = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
        if not shutil.which("pkexec"):
            self.msg.setText("This needs “pkexec” (polkit), which isn't installed on this computer.")
            return
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._finished)
        self._done = False
        self.proc.start("pkexec", [py, "-I", str(helper), what] + (["25"] if what == "install" else []))

    def _read(self):
        for line in bytes(self.proc.readAllStandardOutput()).decode(errors="replace").splitlines():
            try:
                st = json.loads(line)
            except ValueError:
                continue
            s = st.get("status")
            if s == "listening":
                self.msg.setText("Now press OK on the remote (once is enough)…")
            elif s == "noscan":
                self.msg.setText("Got the button, but this remote's receiver doesn't tell Linux which button it "
                                 "was, so it can't be remapped this way. Sorry: use Enter on the keyboard side.")
            elif s == "done":
                self._done = True
                self.msg.setText(f"Done: OK on “{st.get('name')}” now works as Enter. If TV mode is open, close "
                                 "and reopen it.")
            elif s == "removed":
                self._done = True
                self.msg.setText("The fix is removed; the OK button is back to normal.")
            elif s in ("nothing", "error"):
                self.msg.setText(st.get("message", "That didn't work."))

    def _finished(self, code, _status):
        if not self._done and code in (126, 127):
            self.msg.setText("Cancelled (no password given). Nothing was changed.")

    def done(self, r):
        from PySide6.QtCore import QProcess

        p = getattr(self, "proc", None)
        if p is not None and p.state() != QProcess.ProcessState.NotRunning:
            p.kill()
        super().done(r)
