"""SYS-361 (#742): a log file that starts a new segment each day (and by size) and deletes segments by age.

The first line of a segment records when it started; a rotated segment carries that time in its name
(`web_server.log.YYYYMMDD-HHMMSS`). A file without the first line was written by the handler before this one: it is
renamed to `<name>.legacy-...` and never deleted here. While another process holds that file it cannot be renamed;
new lines then go to `<name>.spare`, so none lands in a file that is never deleted.
"""
import glob
import os
import re
import sys
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler

HEADER = "# log segment start="
STAMP = "%Y%m%d-%H%M%S"


class AgedRotatingFileHandler(RotatingFileHandler):
    def __init__(self, filename, maxBytes, backupCount, retention_days, clock=datetime.now, encoding="utf-8"):
        self.retention = timedelta(days=retention_days)
        self.clock = clock
        super().__init__(filename, maxBytes=maxBytes, backupCount=backupCount, encoding=encoding, delay=True)
        self.name_base = self.baseFilename           # rotated segments take this name, whichever file is active
        self.spare = self.name_base + ".spare"
        with self.lock:
            if os.path.exists(self.baseFilename) and os.path.getsize(self.baseFilename) and self._start() is None:
                self.doRollover()
            if self.baseFilename != self.spare and os.path.exists(self.spare):
                self._retire_spare()

    def _retire_spare(self):
        """A spare file left by an earlier run becomes an ordinary segment, so that it ages out."""
        active, self.baseFilename = self.baseFilename, self.spare
        start = self._start()
        self.baseFilename = active
        if start is not None:
            try:
                os.rename(self.spare, "%s.%s" % (self.name_base, start.strftime(STAMP)))
            except OSError as e:
                sys.stderr.write("log rotation failed: %s\n" % type(e).__name__)

    def _start(self):
        """When the active file began, or None when it has no header."""
        try:
            with open(self.baseFilename, encoding="utf-8", errors="replace") as f:
                first = f.readline()
            return datetime.fromisoformat(first[len(HEADER):].strip()) if first.startswith(HEADER) else None
        except (OSError, ValueError):
            return None

    def _idle(self):
        """The active file holds its first line and nothing else."""
        if self._start() is None:
            return False
        with open(self.baseFilename, "rb") as f:
            f.readline()
            return not f.read(1)

    def _open(self):
        stream = super()._open()
        if stream.tell() == 0:
            self.segment_start = self.clock()
            stream.write(HEADER + self.segment_start.isoformat(timespec="seconds") + "\n")
            stream.flush()
        else:
            self.segment_start = self._start()
        return stream

    def shouldRollover(self, record):
        if self.stream is None:
            self.stream = self._open()
        if self.segment_start is None or self.segment_start.date() != self.clock().date():
            return 1
        return super().shouldRollover(record)

    def doRollover(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        if os.path.exists(self.baseFilename) and self._idle():
            try:
                os.remove(self.baseFilename)      # only the first line: a quiet day leaves no file behind
            except OSError as e:
                sys.stderr.write("log rotation failed: %s\n" % type(e).__name__)
        if os.path.exists(self.baseFilename):
            start = self._start()
            name = "%s.%s" % (self.name_base,
                              "legacy-" + self.clock().strftime(STAMP) if start is None else start.strftime(STAMP))
            target, n = name, 1
            while os.path.exists(target):
                target, n = "%s.%d" % (name, n), n + 1
            try:
                os.rename(self.baseFilename, target)
            except OSError as e:          # another process holds it: keep appending, try again on the next line
                sys.stderr.write("log rotation failed: %s\n" % type(e).__name__)
                if start is None:         # the old log: no new line may go into it
                    self.baseFilename = self.spare
        self.stream = self._open()
        self.prune()

    def _segments(self):
        """(start, path) of the rotated segments this handler wrote, oldest first."""
        pattern = re.compile(re.escape(os.path.basename(self.name_base)) + r"\.(\d{8}-\d{6})(\.\d+)?$")
        found = []
        for path in glob.glob(glob.escape(self.name_base) + ".*"):
            m = pattern.match(os.path.basename(path))
            if m:
                found.append((datetime.strptime(m.group(1), STAMP), path))
        return sorted(found)

    def prune(self):
        """Delete segments that started more than `retention` ago (and the oldest beyond backupCount).
        Returns one line per file that could not be deleted."""
        segments, limit, failed = self._segments(), self.clock() - self.retention, []
        surplus = max(0, len(segments) - self.backupCount)
        for i, (start, path) in enumerate(segments):
            if start < limit or i < surplus:
                try:
                    os.remove(path)
                except OSError as e:
                    failed.append("could not delete %s: %s" % (os.path.basename(path), type(e).__name__))
        return failed

    def maintain(self):
        """The same without a new line being written: close yesterday's segment, then delete by age."""
        with self.lock:
            if self.stream is None:
                self.stream = self._open()
            if self.segment_start is None or self.segment_start.date() != self.clock().date():
                self.doRollover()
            return self.prune()
