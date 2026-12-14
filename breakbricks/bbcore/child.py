"""What every child process has in common: it reports into progress.json and stops when a file "cancel" appears
beside it. A crash of the engine then ends this process, not Blender."""
import json
import os
import time


class Cancelled(Exception):
    pass


class Report:
    """Progress of a job. Messages of errors are shown to the user as they are."""

    def __init__(self, path):
        self.path, self.text = path, ""
        self.stop = os.path.join(os.path.dirname(os.path.abspath(path)), "cancel")
        self.done = self.of = 0
        self._last = 0.0

    def stage(self, text, of=0):
        self.text, self.done, self.of = text, 0, of
        self._write("run")

    def __call__(self, done, of):
        """False once the user has cancelled"""
        self.done, self.of = int(done), int(of)
        if time.monotonic() - self._last > 0.2:
            self._write("run")
        return not os.path.exists(self.stop)

    def check(self):
        if os.path.exists(self.stop):
            raise Cancelled

    def _write(self, state, message=None):
        self._last = time.monotonic()
        temporary = self.path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump({"state": state, "done": self.done, "of": self.of, "message": message or self.text}, handle)
        for _ in range(50):
            try:
                return os.replace(temporary, self.path)
            except PermissionError:         # Windows: Blender is reading it this moment
                time.sleep(0.02)

    def run(self, work):
        """work(self) -> exit code: 0 done, 1 cancelled, 2 error"""
        try:
            self.check()
            work(self)
            self._write("done")
            return 0
        except Cancelled:
            self._write("cancelled")
            return 1
        except BaseException as error:      # a panic of the engine is no Exception
            told = getattr(error, "for_user", False)
            self._write("error", str(error) if told else f"{type(error).__name__}: {error}")
            return 2


def write_whole(path, write):
    """write(temporary path), then into place: a reader never sees half a file"""
    temporary = path + ".part"
    write(temporary)
    os.replace(temporary, path)
