"""Fronta úloh (instalace, odebrání, aktualizace) – sekvenční zpracování s logem."""
import threading
from PyQt6.QtCore import QObject, QProcess, pyqtSignal, Qt, QProcessEnvironment
from PyQt6.QtWidgets import (QFrame, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                             QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QWidget)


class Job:
    def __init__(self, op, on_done=None):
        self.op = op
        self.on_done = on_done
        self.state = "čeká"     # čeká | běží | hotovo | chyba
        self.log = []
        self.progress = -1


class _PySig(QObject):
    log = pyqtSignal(str)
    progress = pyqtSignal(int)
    finished = pyqtSignal(bool, str)


class JobRunner(QObject):
    changed = pyqtSignal()
    job_log = pyqtSignal(object, str)
    job_finished = pyqtSignal(object, bool)

    def __init__(self):
        super().__init__()
        self.jobs = []
        self.current = None
        self.proc = None

    def add(self, op, on_done=None):
        if op is None:
            return None
        j = Job(op, on_done)
        self.jobs.append(j)
        self.changed.emit()
        self._next()
        return j

    def pending_count(self):
        return sum(1 for j in self.jobs if j.state in ("čeká", "běží"))

    def _append(self, job, text):
        for line in text.replace("\r", "\n").splitlines():
            line = line.rstrip()
            if line:
                job.log.append(line)
                self.job_log.emit(job, line)

    def _next(self):
        if self.current:
            return
        nxt = next((j for j in self.jobs if j.state == "čeká"), None)
        if not nxt:
            self.changed.emit()
            return
        self.current = nxt
        nxt.state = "běží"
        self.changed.emit()
        op = nxt.op
        if op.cmd:
            self._append(nxt, "$ " + " ".join(op.cmd))
            self.proc = QProcess()
            env = QProcessEnvironment.systemEnvironment()
            env.insert("LC_ALL", "C")
            self.proc.setProcessEnvironment(env)
            self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            self.proc.readyReadStandardOutput.connect(
                lambda: self._append(nxt, bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")))
            self.proc.finished.connect(lambda code, status: self._proc_done(nxt, code, status))
            self.proc.errorOccurred.connect(lambda err: self._proc_error(nxt, err))
            self.proc.start(op.cmd[0], op.cmd[1:])
        else:
            sig = _PySig()
            nxt._sig = sig
            sig.log.connect(self._py_log)
            sig.progress.connect(self._py_progress)
            sig.finished.connect(self._py_finished)

            def run():
                try:
                    op.func(sig.log.emit, sig.progress.emit)
                    sig.finished.emit(True, "")
                except Exception as e:  # noqa
                    sig.finished.emit(False, f"CHYBA: {e}")
            threading.Thread(target=run, daemon=True).start()

    def _proc_done(self, job, code, status):
        if code == 126 and job.op.cmd and job.op.cmd[0] == "pkexec":
            self._append(job, "Ověření heslem bylo zrušeno (pkexec 126).")
        elif code == 127 and job.op.cmd and job.op.cmd[0] == "pkexec":
            self._append(job, "Není oprávnění nebo chybí polkit agent (pkexec 127).")
        elif code != 0:
            self._append(job, f"Návratový kód: {code}")
        self._finish(job, code == 0 and status == QProcess.ExitStatus.NormalExit)

    def _py_log(self, text):
        if self.current:
            self._append(self.current, text)

    def _py_progress(self, v):
        if self.current:
            self._progress(self.current, v)

    def _py_finished(self, ok, err):
        if self.current:
            if err:
                self._append(self.current, err)
            self._finish(self.current, ok)

    def _proc_error(self, job, err):
        if err == QProcess.ProcessError.FailedToStart and job is self.current:
            self._append(job, f"Příkaz nelze spustit: {job.op.cmd[0]}")
            self._finish(job, False)

    def _progress(self, job, v):
        job.progress = v
        self.changed.emit()

    def _finish(self, job, ok):
        if job is not self.current:
            return
        job.state = "hotovo" if ok else "chyba"
        job.progress = 100 if ok else job.progress
        self._append(job, "✔ Hotovo" if ok else "✖ Úloha selhala")
        self.current = None
        self.proc = None
        self.job_finished.emit(job, ok)
        if job.on_done:
            job.on_done(ok)
        self.changed.emit()
        self._next()

    def cancel_current(self):
        if self.proc and self.current:
            self.proc.kill()

    def clear_done(self):
        self.jobs = [j for j in self.jobs if j.state in ("čeká", "běží")]
        self.changed.emit()


class JobsPanel(QFrame):
    ICON = {"čeká": "⏳", "běží": "▶", "hotovo": "✔", "chyba": "✖"}

    def __init__(self, runner):
        super().__init__()
        self.setObjectName("jobs")
        self.runner = runner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 8)
        head = QHBoxLayout()
        self.title = QLabel("<b>Úlohy</b>")
        self.bar = QProgressBar()
        self.bar.setMaximumWidth(260)
        self.bar.setTextVisible(False)
        self.bar.hide()
        btn_cancel = QPushButton("Přerušit")
        btn_cancel.clicked.connect(runner.cancel_current)
        btn_clear = QPushButton("Vyčistit hotové")
        btn_clear.clicked.connect(runner.clear_done)
        self.btn_hide = QPushButton("Skrýt")
        head.addWidget(self.title)
        head.addWidget(self.bar)
        head.addStretch()
        head.addWidget(btn_cancel)
        head.addWidget(btn_clear)
        head.addWidget(self.btn_hide)
        lay.addLayout(head)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        split.addWidget(self.list)
        split.addWidget(self.log)
        split.setSizes([300, 700])
        lay.addWidget(split)
        self.list.currentRowChanged.connect(self._show)
        runner.changed.connect(self.refresh)
        runner.job_log.connect(self._on_log)

    def refresh(self):
        cur = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        for j in self.runner.jobs:
            it = QListWidgetItem(f"{self.ICON[j.state]}  {j.op.title}")
            self.list.addItem(it)
        self.list.blockSignals(False)
        running = self.runner.current
        if running:
            self.bar.show()
            if running.progress >= 0:
                self.bar.setRange(0, 100)
                self.bar.setValue(running.progress)
            else:
                self.bar.setRange(0, 0)
            idx = self.runner.jobs.index(running)
            self.list.setCurrentRow(idx)
        else:
            self.bar.hide()
            if 0 <= cur < self.list.count():
                self.list.setCurrentRow(cur)
        n = self.runner.pending_count()
        self.title.setText(f"<b>Úlohy</b> ({n} ve frontě)" if n else "<b>Úlohy</b>")

    def _show(self, row):
        self.log.clear()
        if 0 <= row < len(self.runner.jobs):
            self.log.setPlainText("\n".join(self.runner.jobs[row].log))
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _on_log(self, job, line):
        row = self.list.currentRow()
        if 0 <= row < len(self.runner.jobs) and self.runner.jobs[row] is job:
            self.log.appendPlainText(line)
