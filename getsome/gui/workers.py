"""Background jobs (library scans, builds) so the window never freezes."""

from __future__ import annotations

import logging
import traceback

from PySide6.QtCore import QObject, QThread, Signal

from .. import builder, library, model

_log = logging.getLogger("getsome.gui")


class ScanWorker(QThread):
    progress = Signal(int, int, str)
    finished_ok = Signal(list)
    failed = Signal(str)

    def __init__(self, movies: bool = False):
        super().__init__()
        self.movies = movies

    def run(self):
        try:
            fn = library.scan_movie_library if self.movies else library.scan
            shows = fn(lambda i, n, name: self.progress.emit(i, n, name))
            self.finished_ok.emit(shows)
        except Exception as e:
            _log.exception("library scan failed")
            self.failed.emit(str(e))


class VacuumTubeWorker(QThread):
    """Settings → VacuumTube: download the AppImage (or flatpak=True: install the Flatpak)."""
    progress = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, flatpak: bool = False):
        super().__init__()
        self.flatpak = flatpak

    def run(self):
        from .. import vacuumtube as vt

        try:
            if self.flatpak:
                inst = vt.install_flatpak(lambda what: self.progress.emit(what + "…"))
                self.finished_ok.emit(inst.where)
            else:
                def prog(done, total):
                    self.progress.emit(f"Downloading… {done / 1e6:.0f}" + (f" of {total / 1e6:.0f} MB" if total else " MB"))
                self.finished_ok.emit(str(vt.download(prog)))
        except vt.VTError as e:
            self.failed.emit(str(e))
        except Exception as e:
            _log.exception("VacuumTube download failed")
            self.failed.emit(str(e))


class MusicScanWorker(QThread):
    """Settings → Music → Scan music now (books=True: Audiobooks → Scan audiobooks now)."""
    progress = Signal(int, int, str)
    done = Signal(int)                          # files found
    failed = Signal(str)

    def __init__(self, books: bool = False):
        super().__init__()
        self.books = books

    def run(self):
        from .. import booklib, musiclib

        try:
            lib = booklib if self.books else musiclib
            data = lib.scan(lambda i, n, name: self.progress.emit(i, n, name))
            self.done.emit(len(data.get("files") or {}))
        except Exception as e:
            _log.exception("music scan failed")
            self.failed.emit(str(e))


class BuildWorker(QThread):
    line = Signal(str)
    step = Signal(str)
    channel_started = Signal(int, int, str)     # index, total, name
    done = Signal(list)                         # [(name, error)]

    def __init__(self, channels: list[model.Channel], all_channels: list[model.Channel]):
        super().__init__()
        self.channels, self.all_channels = channels, all_channels

    def run(self):
        failures = []
        try:
            for i, ch in enumerate(self.channels):
                self.channel_started.emit(i, len(self.channels), f"{ch.number} {ch.name}")
                fails = builder.build([ch], self.all_channels, log=self.line.emit,
                                      step=lambda s, ch=ch: self.step.emit(s))
                failures += [(c.name, err) for c, err in fails]
        except Exception as e:
            self.line.emit(traceback.format_exc())
            failures.append(("build", str(e)))
        self.done.emit(failures)



def schedule_cmd(which: str, *args: str) -> tuple[list[str], dict]:
    """A command line (and environment) that runs `getsome ARGS` on another schedule (the Future one) in a
    child process: FS42 works on one schedule per process."""
    import os
    import sys

    env = dict(os.environ, GETSOME_SCHEDULE=which, PYTHONUNBUFFERED="1")
    return [sys.executable, "-m", "getsome", *args], env


class ScheduleBuildWorker(QThread):
    """BuildWorker's signals, for a schedule built in a child process (`getsome build --progress`)."""
    line = Signal(str)
    step = Signal(str)
    channel_started = Signal(int, int, str)
    done = Signal(list)

    def __init__(self, which: str, names: list[str]):
        super().__init__()
        self.which, self.names = which, names

    def run(self):
        import subprocess

        from .. import paths

        failures = []
        cmd, env = schedule_cmd(self.which, "build", "--progress", *self.names)
        try:
            proc = subprocess.Popen(cmd, cwd=str(paths.APP_DIR.parent), env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            assert proc.stdout
            finished = False
            for raw in proc.stdout:
                text = raw.rstrip("\n")
                if text.startswith("@@CHAN\t"):
                    _t, i, n, name = text.split("\t", 3)
                    self.channel_started.emit(int(i), int(n), name)
                elif text.startswith("@@STEP\t"):
                    self.step.emit(text.split("\t", 1)[1])
                elif text.startswith("@@FAIL\t"):
                    _t, name, err = (text.split("\t", 2) + [""])[:3]
                    failures.append((name, err))
                elif text == "@@DONE":
                    finished = True
                else:
                    self.line.emit(text)
            rc = proc.wait()
            if not finished:
                failures.append(("build", f"the build stopped early (code {rc}); see details"))
        except Exception as e:
            self.line.emit(traceback.format_exc())
            failures.append(("build", str(e)))
        self.done.emit(failures)


class ScheduleSwapWorker(QThread):
    """Copy / erase / export / restore (schedules.py) off the GUI thread. The GUI thread's schedule choice is
    passed on (paths.using_schedule is per thread)."""
    done = Signal(object)            # None, or the error text

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.fn()
            self.done.emit(None)
        except Exception as e:
            from .. import schedules

            if not isinstance(e, schedules.ScheduleError):
                import logging

                logging.getLogger("getsome.schedules").exception("schedule change failed")
            self.done.emit(str(e) or e.__class__.__name__)


class UpkeepSignals(QObject):
    """Upkeep runs on a plain daemon thread (closing the window mid-update is fine:
    a half-finished rebuild is redone next time); this hands the result to the GUI."""
    done = Signal(list)                         # names of channels it updated

    def start(self) -> None:
        from .. import upkeep

        upkeep.run_in_background(self.done.emit)


class UpdateWorker(QThread):
    """updater.check() or updater.apply() off the GUI thread."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, what: str):
        super().__init__()
        self.what = what

    def run(self):
        from .. import updater

        try:
            self.done.emit(updater.check() if self.what == "check" else updater.apply())
        except Exception as e:
            _log.exception("update %s failed", self.what)
            self.failed.emit(str(e))


class Background(QObject):
    """Run fn() on a daemon thread and hand its result (or None on error) to the GUI."""
    done = Signal(object)

    def start(self, fn) -> None:
        import threading

        def work():
            try:
                res = fn()
            except Exception:
                _log.exception("background job failed")
                res = None
            self.done.emit(res)

        threading.Thread(target=work, daemon=True).start()


class RecheckWorker(QThread):
    """recheck.run() off the GUI thread."""
    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def run(self):
        from .. import recheck

        try:
            self.done.emit(recheck.run(progress=lambda i, n, name: self.progress.emit(i, n, name)))
        except recheck.Busy as e:
            self.failed.emit(str(e))
        except Exception as e:
            _log.exception("recheck failed")
            self.failed.emit(str(e))


class NewsWorker(QThread):
    """Settings → News channels: run the news helper (getsome/newsfeed.py) as its own process, so the setup window
    itself never goes online either. args: ["--test", "aje", …] or ["--get-tools"]. Each line it prints is passed on."""
    line = Signal(str)
    done = Signal(bool)

    def __init__(self, args: list[str]):
        super().__init__()
        self.args = args

    def run(self):
        import subprocess

        from .. import newsfeed, paths

        ok = False
        try:
            proc = subprocess.Popen(newsfeed.helper_cmd(*self.args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, cwd=str(paths.APP_DIR.parent))
            for ln in proc.stdout:
                if ln.strip():
                    self.line.emit(ln.strip())
            ok = proc.wait() == 0
        except Exception as e:
            _log.exception("news helper failed")
            self.line.emit(f"FAILED {e}")
        self.done.emit(ok)
