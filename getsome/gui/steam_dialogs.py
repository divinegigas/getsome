"""Settings → System & fixes → Steam (owner, 12 Dec): remove the Flathub Flatpak Steam, and install Fedora's own
("full fat") Steam, adding RPM Fusion when it's needed. The install runs steam_helper.py as root through pkexec, the
same helper channel 97 uses (getsome/steamapp.py)."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout

from .. import steamapp
from .dialogs import button, h2


def add_steam_fix_section(dlg, lay) -> None:
    lay.addWidget(h2("Steam (channel 97)"))
    row = QHBoxLayout()
    label = QLabel("")
    label.setObjectName("dim")
    label.setWordWrap(True)
    row.addWidget(label, 1)
    install_btn = button("Install regular Steam…")
    remove_btn = button("Remove Flatpak Steam…", "danger")
    row.addWidget(install_btn)
    row.addWidget(remove_btn)
    lay.addLayout(row)

    def refresh():
        app, flat = steamapp.app_installed(), steamapp.flatpak_installed()
        if app and flat:
            text = ("The regular Steam is installed, and so is the old Flatpak Steam. Channel 97 opens the regular "
                    "one; you can remove the Flatpak.")
        elif app:
            text = "The regular Steam is installed. Channel 97 opens it."
        elif flat:
            text = ("Only the Flatpak Steam is here. It can't use library folders on other drives. Remove it, then "
                    "install the regular Steam (needs your password once).")
        else:
            text = "Steam isn't on this computer. Install the regular Steam (needs your password once)."
        label.setText(text)
        install_btn.setVisible(not app)
        remove_btn.setVisible(flat)

    def install():
        SteamInstallDialog(dlg).exec()
        refresh()

    def remove():
        ok = QMessageBox.question(
            dlg, "Remove Flatpak Steam",
            "Quit and remove the Flatpak Steam?\n\nIts downloaded games and settings stay in your home folder "
            "(~/.var/app/com.valvesoftware.Steam): nothing is deleted. You'll sign in again in the regular Steam.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if ok != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            worked, msg = steamapp.remove_flatpak()
        finally:
            QApplication.restoreOverrideCursor()
        refresh()
        if worked and not steamapp.app_installed():
            again = QMessageBox.question(dlg, "Remove Flatpak Steam",
                                         msg + "\n\nInstall the regular Steam now? (It asks for your password.)",
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if again == QMessageBox.Yes:
                install()
        elif worked:
            QMessageBox.information(dlg, "Remove Flatpak Steam", msg)
        else:
            QMessageBox.warning(dlg, "Remove Flatpak Steam", msg)

    install_btn.clicked.connect(install)
    remove_btn.clicked.connect(remove)
    refresh()


class SteamInstallDialog(QDialog):
    """Runs steam_helper.py as root through pkexec and shows what it says."""

    def __init__(self, parent=None):
        import shutil

        from PySide6.QtCore import QProcess

        super().__init__(parent)
        self.setWindowTitle("Install Steam")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.addWidget(h2("Install the regular Steam"))
        self.msg = QLabel("Enter your password when asked…")
        self.msg.setWordWrap(True)
        f = self.msg.font()
        f.setPointSize(f.pointSize() + 3)
        self.msg.setFont(f)
        lay.addWidget(self.msg)
        self.close_btn = button("Close")
        self.close_btn.clicked.connect(self.accept)
        lay.addWidget(self.close_btn, 0, Qt.AlignRight)
        self._done = False
        self._started = False
        if not shutil.which("pkexec"):
            self.msg.setText("This needs “pkexec” (polkit), which isn't installed on this computer.")
            return
        cmd = steamapp.helper_command()
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._finished)
        self.proc.start(cmd[0], cmd[1:])

    def _read(self):
        for line in bytes(self.proc.readAllStandardOutput()).decode(errors="replace").splitlines():
            try:
                st = json.loads(line)
            except ValueError:
                continue
            s = st.get("status")
            if s == "started":
                self._started = True
                self.msg.setText("Getting ready…")
            elif s == "step":
                self.msg.setText(st.get("text", "") + "…")
            elif s == "progress":
                self.msg.setText(f"{st.get('text', 'Installing Steam')}…  {st.get('pct', 0)}%")
            elif s == "done":
                self._done = True
                self.msg.setText("Done: the regular Steam is installed. Channel 97 opens it from now on (the first "
                                 "start updates Steam and asks you to sign in)." if not st.get("already") else
                                 "The regular Steam was already installed.")
            elif s == "error":
                self.msg.setText(st.get("message", "That didn't work."))

    def _finished(self, code, _status):
        if self._done or self._started:
            return
        err = bytes(self.proc.readAllStandardError()).decode(errors="replace")
        self.msg.setText(steamapp.pkexec_message(code, err))

    def done(self, r):
        from PySide6.QtCore import QProcess

        p = getattr(self, "proc", None)
        if p is not None and p.state() != QProcess.ProcessState.NotRunning:
            if self._started and not self._done:
                self.msg.setText("Still installing: please wait for it to finish.")
                return                          # killing dnf halfway could leave a half-done install
            p.kill()
        super().done(r)
