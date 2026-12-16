"""Qwen Chat launcher: runs Qwen4-35B-A3B on the GPU with llama.cpp and opens llama.cpp's chat app (Llama Chat)
in its own window, with free local web search (SearXNG) as tools.

  qwenchat.py              open the launcher
  qwenchat.py --autostart  open it and start the last-used profile right away (desktop shortcut)
  qwenchat.py --stop       stop and unload everything (no window)

Fully separate from the Claude Code local setup: own engine copy (engine\\qwenchat-server.exe), port 8090,
own SearXNG (8889) and web tools server (8899). Only the model files in D:\\AIModels\\Qwen4 are shared.
"""
import json, os, subprocess, sys, time, urllib.request
import psutil
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout,
                             QWidget, QDialog)

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, 'profiles.json'), encoding='utf-8'))
SETTINGS = os.path.join(HERE, 'settings.json')
LOGS = os.path.join(HERE, 'logs')
SERVER_LOG = os.path.join(LOGS, 'server.log')
PORT = CFG['port']
URL = f'http://127.0.0.1:{PORT}'
ENGINE = os.path.join(HERE, CFG['engine'])
ENGINE_NAME = os.path.basename(ENGINE).lower()
VENV_PY = os.path.join(HERE, 'venv', 'Scripts', 'python.exe')
NO_WINDOW = 0x08000000
RAM_WARN_GB = 1.5           # status turns orange below this much free RAM
RAM_GUARD_GB = 0.5          # stop the model if free RAM stays below this for 5 s (Windows would start freezing)

os.makedirs(LOGS, exist_ok=True)


# ------------------------------------------------------------------ helpers
def load_settings():
    d = {'profile': CFG['default_profile'], 'thinking': CFG['default_thinking'], 'web': True,
         'stop_on_close': True, 'open_chat': True}
    try: d.update(json.load(open(SETTINGS, encoding='utf-8')))
    except Exception: pass
    return d


def save_settings(s):
    json.dump(s, open(SETTINGS, 'w', encoding='utf-8'), indent=2)


def http_ok(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r: return r.status == 200
    except Exception:
        return False


def procs(match):
    """Processes whose name or command line matches (case-insensitive)."""
    out = []
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            text = ((p.info['name'] or '') + ' ' + ' '.join(p.info['cmdline'] or [])).lower()
            if match(p.info['name'] or '', text): out.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return out


def our_server(): return procs(lambda n, t: n.lower() == ENGINE_NAME)
def our_tools(): return procs(lambda n, t: 'search_server.py' in t and HERE.lower() in t)
def our_searxng(): return procs(lambda n, t: 'searx.webapp' in t and HERE.lower() in t)
def other_llama(): return procs(lambda n, t: n.lower() in ('llama-server.exe', 'llama-server'))


def kill(ps):
    for p in ps:
        try: p.kill()
        except psutil.Error: pass
    psutil.wait_procs(ps, timeout=5)


def stop_all():
    kill(our_server()); kill(our_tools()); kill(our_searxng())


def vram():
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=3, creationflags=NO_WINDOW).stdout
        used, total = [int(x) for x in out.strip().split(',')]
        return used / 1024, total / 1024
    except Exception:
        return None, None


def find_browser():
    pf, pfx, la = os.environ.get('ProgramFiles', r'C:\Program Files'), os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), os.environ.get('LOCALAPPDATA', '')
    for p in [rf'{pf}\BraveSoftware\Brave-Browser\Application\brave.exe', rf'{la}\BraveSoftware\Brave-Browser\Application\brave.exe',
              rf'{pfx}\Microsoft\Edge\Application\msedge.exe', rf'{pf}\Microsoft\Edge\Application\msedge.exe',
              rf'{pf}\Google\Chrome\Application\chrome.exe', rf'{la}\Google\Chrome\Application\chrome.exe']:
        if os.path.exists(p): return p
    return None


def open_chat():
    """Llama Chat in its own app window with its own browser profile: chats are stored in E:\\QwenChat\\browser,
    separate from your normal browsing."""
    b = find_browser()
    if not b:
        os.startfile(URL); return
    subprocess.Popen([b, f'--app={URL}', f'--user-data-dir={os.path.join(HERE, "browser")}', '--no-first-run',
                      '--no-default-browser-check', '--window-size=1280,900'], creationflags=NO_WINDOW)


def make_icon():
    pm = QPixmap(64, 64); pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor('#6d4aff')); p.setPen(Qt.PenStyle.NoPen); p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    p.setPen(QColor('white')); f = QFont('Segoe UI', 30, QFont.Weight.Bold); p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, 'Q'); p.end()
    ico = os.path.join(HERE, 'qwenchat.ico')
    if not os.path.exists(ico): pm.save(ico, 'ICO')
    return QIcon(pm)


# ------------------------------------------------------------------ window
class Launcher(QMainWindow):
    def __init__(self, autostart=False):
        super().__init__()
        self.s = load_settings()
        self.state = 'stopped'      # stopped | loading | ready
        self.t0 = 0
        self.low_ram_ticks = 0
        self.running_key = None
        self.setWindowTitle('Qwen Chat')
        self.setWindowIcon(make_icon())
        self.setMinimumWidth(520)

        root = QWidget(); v = QVBoxLayout(root); v.setSpacing(10)
        self.status = QLabel(); self.status.setStyleSheet('font-size:15px;font-weight:600'); v.addWidget(self.status)

        g = QGridLayout(); g.setColumnStretch(1, 1)
        g.addWidget(QLabel('Profile'), 0, 0)
        self.profile = QComboBox()
        for p in CFG['profiles']: self.profile.addItem(p['name'], p['key'])
        g.addWidget(self.profile, 0, 1)
        self.pdesc = QLabel(); self.pdesc.setWordWrap(True); self.pdesc.setStyleSheet('color:#888')
        g.addWidget(self.pdesc, 1, 1)
        g.addWidget(QLabel('Thinking'), 2, 0)
        self.think = QComboBox()
        for t in CFG['thinking']: self.think.addItem(f"{t['name']}: {t['desc']}", t['key'])
        g.addWidget(self.think, 2, 1)
        tip = QLabel('Default for new messages. You can also change it per chat inside the chat window.')
        tip.setStyleSheet('color:#888'); tip.setWordWrap(True); g.addWidget(tip, 3, 1)
        v.addLayout(g)

        self.web = QCheckBox('Web search tools (local SearXNG, free, no key)'); v.addWidget(self.web)
        self.autoopen = QCheckBox('Open the chat window when the model is ready'); v.addWidget(self.autoopen)
        self.stopclose = QCheckBox('Stop and unload the model when this launcher closes'); v.addWidget(self.stopclose)

        h = QHBoxLayout()
        self.b_start = QPushButton('Start'); self.b_chat = QPushButton('Open chat'); self.b_stop = QPushButton('Stop && unload')
        for b in (self.b_start, self.b_chat, self.b_stop): b.setMinimumHeight(34); h.addWidget(b)
        v.addLayout(h)
        self.progress = QProgressBar(); self.progress.setRange(0, 0); self.progress.hide(); v.addWidget(self.progress)

        line = QFrame(); line.setFrameShape(QFrame.Shape.HLine); v.addWidget(line)
        self.stats = QLabel(); self.stats.setStyleSheet('font-family:Consolas;color:#aaa'); v.addWidget(self.stats)
        h2 = QHBoxLayout(); self.b_log = QPushButton('Show log'); h2.addWidget(self.b_log); h2.addStretch()
        self.ram_note = QLabel(f'RAM guard: stops the model if free RAM < {RAM_GUARD_GB} GB')
        self.ram_note.setStyleSheet('color:#777'); h2.addWidget(self.ram_note); v.addLayout(h2)
        self.setCentralWidget(root)

        # restore choices
        self.profile.setCurrentIndex(max(0, self.profile.findData(self.s['profile'])))
        self.think.setCurrentIndex(max(0, self.think.findData(self.s['thinking'])))
        self.web.setChecked(self.s['web']); self.autoopen.setChecked(self.s['open_chat']); self.stopclose.setChecked(self.s['stop_on_close'])
        self.profile.currentIndexChanged.connect(self.on_choice); self.think.currentIndexChanged.connect(self.on_choice)
        self.web.toggled.connect(self.on_choice)
        self.b_start.clicked.connect(self.start); self.b_stop.clicked.connect(self.stop); self.b_chat.clicked.connect(open_chat)
        self.b_log.clicked.connect(self.show_log)

        # already running (e.g. launcher was closed with "keep running")?
        if our_server() and http_ok(URL + '/health'):
            self.state = 'ready'
            try: self.running_key = json.load(open(os.path.join(LOGS, 'running.json')))
            except Exception: self.running_key = None
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(1000)
        self.on_choice(); self.tick()
        if autostart:
            if self.state == 'ready': open_chat()
            else: QTimer.singleShot(300, self.start)

    # ----- ui state
    def selected(self):
        p = next(x for x in CFG['profiles'] if x['key'] == self.profile.currentData())
        t = next(x for x in CFG['thinking'] if x['key'] == self.think.currentData())
        return p, t

    def on_choice(self, *_):
        p, t = self.selected()
        self.pdesc.setText(f"{p['desc']}  Needs ~{p['ram_gb']:.0f} GB RAM.")
        self.s.update(profile=p['key'], thinking=t['key'], web=self.web.isChecked(),
                      open_chat=self.autoopen.isChecked(), stop_on_close=self.stopclose.isChecked())
        save_settings(self.s); self.refresh_buttons()

    def wanted_key(self):
        p, t = self.selected(); return {'profile': p['key'], 'thinking': t['key'], 'web': self.web.isChecked()}

    def refresh_buttons(self):
        changed = self.state == 'ready' and self.running_key not in (None, self.wanted_key())
        self.b_start.setText('Restart with these settings' if changed else 'Start')
        self.b_start.setEnabled(self.state == 'stopped' or changed)
        self.b_chat.setEnabled(self.state == 'ready')
        self.b_stop.setEnabled(self.state != 'stopped')

    def tick(self):
        vm = psutil.virtual_memory(); free = vm.available / 2**30
        used, total = vm.used / 2**30, vm.total / 2**30
        vu, vt = vram()
        srv = our_server()
        mem = sum(p.memory_info().rss for p in srv) / 2**30 if srv else 0
        self.stats.setText(f"RAM  {used:4.1f} / {total:.0f} GB used   {free:4.1f} GB free   model {mem:4.1f} GB\n"
                           + (f"VRAM {vu:4.1f} / {vt:.1f} GB used" if vu is not None else 'VRAM n/a'))
        if self.state == 'loading':
            secs = int(time.time() - self.t0)
            if http_ok(URL + '/health'):
                self.state = 'ready'; self.progress.hide()
                json.dump(self.running_key, open(os.path.join(LOGS, 'running.json'), 'w'))
                if self.autoopen.isChecked(): open_chat()
            elif not srv:
                self.state = 'stopped'; self.progress.hide(); kill(our_tools())
                self.show_error('The model server stopped while loading.')
            elif secs > 300:
                self.stop(); self.show_error('The model did not get ready within 5 minutes.')
            else:
                self.status.setText(f'⏳ Loading {self.profile.currentText()}... {secs} s')
        if self.state == 'ready' and not srv:
            self.state = 'stopped'
        if self.state == 'ready':
            p = next((x for x in CFG['profiles'] if self.running_key and x['key'] == self.running_key.get('profile')), None)
            t = next((x for x in CFG['thinking'] if self.running_key and x['key'] == self.running_key.get('thinking')), None)
            web = ' · web search' if self.running_key and self.running_key.get('web') else ''
            self.status.setText(f"🟢 Ready: {p['name'] if p else 'Qwen4'}{' · thinking ' + t['name'] if t else ''}{web}")
        elif self.state == 'stopped':
            self.status.setText('⚪ Stopped (no RAM/VRAM used)')
        # RAM guard
        low = self.state != 'stopped' and free < RAM_WARN_GB
        self.ram_note.setStyleSheet('color:#e69500;font-weight:600' if low else 'color:#777')
        self.ram_note.setText(f'Low RAM: {free:.1f} GB free - close some apps' if low else
                              f'RAM guard: stops the model if free RAM < {RAM_GUARD_GB} GB')
        if self.state != 'stopped' and free < RAM_GUARD_GB:
            self.low_ram_ticks += 1
            if self.low_ram_ticks >= 5:
                self.stop()
                QMessageBox.warning(self, 'Qwen Chat', f'Free RAM stayed below {RAM_GUARD_GB} GB, so the model was stopped '
                                    'to keep Windows responsive.\nClose some apps or use the APPS profile, then start again.')
        else:
            self.low_ram_ticks = 0
        self.refresh_buttons()

    # ----- actions
    def start(self):
        p, t = self.selected()
        others = other_llama()
        if others:
            r = QMessageBox.question(self, 'Qwen Chat', 'The Claude local AI model server (llama-server) is running and uses the '
                                     'same RAM/VRAM.\n\nStop it so Qwen Chat can start?\n(The Claude window stays open; its model '
                                     'just unloads.)')
            if r != QMessageBox.StandardButton.Yes: return
            kill(others); time.sleep(1.5)
        if self.state != 'stopped':
            stop_all(); time.sleep(1.5)
        free = psutil.virtual_memory().available / 2**30
        if free < p['ram_gb'] - 1.5:
            r = QMessageBox.question(self, 'Qwen Chat', f"{p['name']} needs about {p['ram_gb']:.0f} GB of RAM but only "
                                     f"{free:.1f} GB is free. It may be slow or get stopped by the RAM guard.\n\nStart anyway?"
                                     + ('' if p['key'] == '2' else '\n(Tip: the APPS profile needs the least RAM.)'))
            if r != QMessageBox.StandardButton.Yes: return
        missing = [f for f in [p['model']] + p.get('files_required', []) if not os.path.exists(f)]
        if missing: return self.show_error('Model file missing:\n' + '\n'.join(missing))

        args = [ENGINE, '-m', p['model']] + CFG['common'] + p['args'] + t['args'] + ['--log-file', SERVER_LOG]
        if not self.web.isChecked():
            i = args.index('--ui-config-file'); del args[i:i + 2]
        if self.web.isChecked() and not our_tools():
            subprocess.Popen([VENV_PY, os.path.join(HERE, 'search_server.py')], cwd=HERE, creationflags=NO_WINDOW,
                             stdout=open(os.path.join(LOGS, 'tools.log'), 'ab'), stderr=subprocess.STDOUT)
        if os.path.exists(SERVER_LOG):
            try: os.replace(SERVER_LOG, SERVER_LOG + '.prev')
            except OSError: pass
        subprocess.Popen(args, cwd=HERE, creationflags=NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.running_key = self.wanted_key()
        self.state = 'loading'; self.t0 = time.time(); self.progress.show(); self.tick()

    def stop(self):
        stop_all()
        self.state = 'stopped'; self.running_key = None; self.progress.hide()
        try: os.remove(os.path.join(LOGS, 'running.json'))
        except OSError: pass
        self.tick()

    def show_error(self, msg):
        tail = ''
        try: tail = ''.join(open(SERVER_LOG, encoding='utf-8', errors='replace').readlines()[-15:])
        except OSError: pass
        QMessageBox.critical(self, 'Qwen Chat', msg + ('\n\nLast log lines:\n' + tail if tail else ''))

    def show_log(self):
        d = QDialog(self); d.setWindowTitle('Model server log (last 200 lines)'); d.resize(900, 500)
        te = QPlainTextEdit(); te.setReadOnly(True); te.setFont(QFont('Consolas', 9))
        try: te.setPlainText(''.join(open(SERVER_LOG, encoding='utf-8', errors='replace').readlines()[-200:]))
        except OSError: te.setPlainText('(no log yet)')
        lay = QVBoxLayout(d); lay.addWidget(te); te.moveCursor(te.textCursor().MoveOperation.End); d.exec()

    def closeEvent(self, e):
        if self.state != 'stopped' and self.stopclose.isChecked():
            self.stop()
        e.accept()


def main():
    if '--stop' in sys.argv:
        stop_all(); return
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    w = Launcher(autostart='--autostart' in sys.argv); w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
