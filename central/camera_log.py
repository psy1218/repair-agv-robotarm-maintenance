"""Faults confirmed by the EQ-02 camera. Kept apart from the robot task database, which is still simulated."""
from datetime import datetime, timezone
import sqlite3
import time

from central.dashboard import QtCore, QtGui
from central.touch import BG, BLUE, GRAY, GREEN, INK, RED, Canvas, length, local

Qt = QtCore.Qt
KEYS = "id", "began", "ended", "state", "peak", "after", "seconds", "photos", "boot"
STATES = {"OPEN": ("고장 중", RED), "RECOVERED": ("복구", GREEN),
          "CHANGED": ("설정 변경", GRAY), "LOST": ("확인 못 함", GRAY), "CHECKED": ("관리자 확인", BLUE)}


class Log:
    """One row from a confirmed fault to the confirmed clean window. A held verdict changes nothing.

    Only a fault watched from start to end is a recovery with a time. Otherwise the end is LOST.
    """
    GAP = 30.0  # Seconds without the camera before the end of a fault is unknown.

    def __init__(self, path, boot):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.start(path, boot)
        except (OSError, sqlite3.Error):
            self.start(":memory:", boot)  # A full or broken card must not stop the display.

    def start(self, path, boot):
        self.db = sqlite3.connect(str(path), isolation_level=None)
        self.db.execute("CREATE TABLE IF NOT EXISTS alarms(id INTEGER PRIMARY KEY, began TEXT, ended TEXT, state TEXT, "
                        "peak REAL, after REAL, seconds REAL, photos TEXT, boot TEXT)")
        if "skip" not in [column[1] for column in self.db.execute("PRAGMA table_info(alarms)")]:
            self.db.execute("ALTER TABLE alarms ADD COLUMN skip TEXT")
        # Nobody watched the window while the Pi was off, so the end of that fault is unknown.
        self.db.execute("UPDATE alarms SET state='LOST' WHERE state='OPEN' AND boot!=?", (boot,))
        self.repair()
        self.boot, self.version, self.setup, self.clock = boot, 0, None, None
        self.up, self.watched, self.before = 0.0, 0.0, None
        self.current = next((r for r in self.rows() if r["state"] == "OPEN"), None)

    def repair(self):
        """Once: older versions counted hours with the program closed as recovery time. The rows stay."""
        if self.db.execute("PRAGMA user_version").fetchone()[0]:
            return
        for row in self.db.execute("SELECT id,began,ended,seconds FROM alarms WHERE state='RECOVERED' AND seconds>3600"):
            print("camera log: not a watched recovery", row, flush=True)
        self.db.execute("UPDATE alarms SET state='LOST' WHERE state='RECOVERED' AND seconds>3600")
        self.db.execute("PRAGMA user_version=1")

    def restart_average(self):
        """The rows stay in the history. A fault that is still open counts when it recovers."""
        return self.write("UPDATE alarms SET skip='1' WHERE state!='OPEN'", ())

    def rows(self, limit=50):
        found = self.db.execute(f"SELECT {','.join(KEYS)} FROM alarms ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(zip(KEYS, row)) for row in found]

    def write(self, text, values):
        try:
            self.db.execute(text, values)
        except sqlite3.Error:
            return False
        self.version += 1
        return True

    def see(self, info, now, photos=None):
        if self.before is not None and now-self.before[0] > self.GAP:
            self.clock = None
        self.measure(info, now)
        value = info.get("pct")
        if not info.get("sensor_valid") or info.get("reason") != "OK" or value is None:
            if self.current and info.get("last") is None:
                self.clock = None  # The camera restarted or got a new reference, so it forgot this fault.
            return
        text = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        setup = {k: v for k, v in (info.get("setup") or {}).items() if k != "hold"}
        if info["status"] == "FAULT":
            if self.current is None:
                if self.write("INSERT INTO alarms(began,state,peak,boot) VALUES(?,'OPEN',?,?)", (text, value, self.boot)):
                    self.current = self.rows(1)[0]
                    self.setup, self.clock = setup, now
            elif value >= self.current["peak"]+.1:
                self.current["peak"] = value
                self.write("UPDATE alarms SET peak=? WHERE id=?", (value, self.current["id"]))
        elif self.current:
            seconds = now-self.clock if self.clock is not None else None
            # A new clean picture, area or sensitivity also ends a fault, but that is not a cleaning.
            state = "CHANGED" if self.setup is not None and setup != self.setup \
                else "LOST" if seconds is None else "RECOVERED"
            self.write("UPDATE alarms SET ended=?,state=?,after=?,seconds=?,photos=? WHERE id=?",
                       (text, state, value, seconds, photos, self.current["id"]))
            self.current = self.setup = self.clock = None

    def check(self, photo):
        """A person looked at a window the camera could not judge. Not a fault and not a recovery."""
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return self.write("INSERT INTO alarms(began,ended,state,photos,boot) VALUES(?,?,'CHECKED',?,?)",
                          (now, now, photo, self.boot))

    def measure(self, info, now):
        """Share of watched time without an open fault, since the dashboard started."""
        if self.before is not None and 0 < now-self.before[0] <= 1 and self.before[1]:
            self.watched += now-self.before[0]
            self.up += (now-self.before[0])*(self.before[1] == "NORMAL")
        self.before = now, info.get("last")

    def stats(self):
        """Faults of the local day. Only confirmed cleanings count for the average."""
        today = datetime.now().strftime("%Y-%m-%d")
        faults, seconds = self.db.execute(
            "SELECT COUNT(*), AVG(CASE WHEN state='RECOVERED' AND skip IS NULL THEN seconds END) FROM alarms "
            "WHERE state!='CHECKED' AND date(began,'localtime')=?", (today,)).fetchone()
        return dict(faults=faults, seconds=seconds, rate=100*self.up/self.watched if self.watched >= 1 else None)


class PhotoPage(Canvas):
    """The two pictures of one past fault. Tap anywhere to return."""

    def __init__(self, model, log, folder, tabs):
        super().__init__(model)
        self.log, self.folder, self.tabs, self.row, self.pictures = log, folder, tabs, None, ()

    def open(self, number):
        self.row = next((r for r in self.log.rows() if r["id"] == number and r["photos"]), None)
        if self.row is None:
            return
        names = ("checked",) if self.row["state"] == "CHECKED" else ("before", "after")
        self.pictures = [QtGui.QImage(str(next(self.folder.glob(f'{self.row["photos"]}_{name}*.jpg'), "")))
                         for name in names]
        self.tabs.hide()
        self.show()

    def mouseReleaseEvent(self, event):
        self.hide()
        self.tabs.show()

    def draw(self, w, h):
        self.p.fillRect(self.rect(), QtGui.QColor(BG))
        row = self.row
        self.box(0, 0, 120, 44, "#1c304b", "#2c4361")
        self.text(0, 0, 120, 44, "‹  작업 이력", 15, INK, True, Qt.AlignHCenter)
        if row["state"] == "CHECKED":
            self.text(134, 0, w-134, 44, "EQ-02  ·  관리자 확인  ·  카메라 판정 아님", 18, INK, True)
            self.box(0, 52, w, h-52, "#0d192b")
            self.picture(self.pictures[0], QtCore.QRectF(8, 60, w-16, h-104))
            self.text(0, h-36, w, 28, f"{local(row['began'])}  ·  이상 없음", 15, BLUE, True, Qt.AlignHCenter)
            return
        self.text(134, 0, w-134, 44, "EQ-02 E202  ·  " + (
            f'{length(row["seconds"])} 만에 복구' if row["state"] == "RECOVERED" else STATES[row["state"]][0]) + "  ·  카메라 실측", 18, INK, True)
        size = (w+8)/2
        for i, (name, image, at, value, color) in enumerate(zip(
                ("청소 전", "청소 후"), self.pictures, (row["began"], row["ended"]), (row["peak"], row["after"]), (RED, GREEN))):
            x = i*size
            self.box(x, 52, size-8, h-52, "#0d192b")
            self.text(x, 56, size-8, 26, name, 17, INK, True, Qt.AlignHCenter)
            self.picture(image, QtCore.QRectF(x+8, 84, size-24, h-124))
            self.text(x, h-34, size-8, 28, f"{local(at)}  ·  오염 {value:.1f}%", 15, color, True, Qt.AlignHCenter)

    def picture(self, image, room):
        if image.isNull():
            self.text(room.x(), room.y(), room.width(), room.height(), "사진 파일 없음", 14, GRAY, False, Qt.AlignHCenter)
            return
        fit = QtCore.QSizeF(image.size()).scaled(room.size(), Qt.KeepAspectRatio)
        self.p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        self.p.drawImage(QtCore.QRectF(room.center().x()-fit.width()/2, room.center().y()-fit.height()/2,
                                       fit.width(), fit.height()), image)
