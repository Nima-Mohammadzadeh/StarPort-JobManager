"""
launcher.py: the Job Manager window on the host PC
==================================================
Starts the app without a command window, shows whether it is running and the address other PCs use, and has the
buttons to stop and restart it. run.bat opens it, so an update does too. The app runs as its own process: closing
this window can leave it running, and opening the window again finds it.

Standard library only. It never imports the app: it asks for the settings in a short child process, as update.py does.
"""
import hashlib
import http.client
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import update

ROOT = os.path.dirname(os.path.abspath(__file__))
UPDATER_CLOSED_IT = 42                  # host_stop.EXIT_CODE
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SETTINGS = ("import json, config as c; from jobmanager.address import lasting; print(json.dumps("
            "{'host': c.HOST, 'port': c.PORT, 'address': lasting(c.ADDRESS, c.HOST, c.PORT)}))")


def python(windowed=False):
    """python.exe, or pythonw.exe, which has no command window. Both sit in the same folder."""
    folder, name = os.path.split(sys.executable)
    if name.lower() in ("python.exe", "pythonw.exe"):
        other = os.path.join(folder, "pythonw.exe" if windowed else "python.exe")
        if os.path.exists(other):
            return other
    return sys.executable


def own_folder(root):
    """Where the log and the note about the open window go: out of the app folder, which updates and backups look at."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    path = os.path.join(base, "JobManager", "host-" + hashlib.sha256(os.path.normcase(root).encode()).hexdigest()[:8])
    os.makedirs(path, exist_ok=True)
    return path


class Host:
    """The running app, seen from outside. Nothing here draws anything."""

    def __init__(self, root, folder):
        self.root, self.log = root, os.path.join(folder, "job_manager.log")
        self.host, self.port, self.address = "0.0.0.0", 5050, ""
        self.child = None
        self.asked_to_stop = False
        self._lock = threading.Lock()           # one start at a time

    @property
    def target(self):
        return "127.0.0.1" if self.host in ("0.0.0.0", "") else self.host

    @property
    def local_url(self):
        return f"http://{'localhost' if self.target == '127.0.0.1' else self.target}:{self.port}"

    def read_settings(self):
        r = subprocess.run([python(), "-c", SETTINGS], cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"), creationflags=NO_WINDOW)
        lines = r.stdout.strip().splitlines()
        if r.returncode or not lines:
            raise update.UpdateError("config.ini could not be read.\n" + "\n".join(lines[-3:]))
        found = json.loads(lines[-1])
        self.host, self.port, self.address = found["host"], found["port"], found["address"]

    def ask(self, method="GET", path="/api/stamp", body=None):
        """The app's answer, or None. Straight to the app, never through a proxy."""
        conn = http.client.HTTPConnection(self.target, self.port, timeout=10)
        try:
            conn.request(method, path, body, {"Content-Type": "application/json"})
            r = conn.getresponse()
            answer = json.loads(r.read())
            return answer if r.status == 200 and isinstance(answer, dict) else None
        except (OSError, ValueError, http.client.HTTPException):
            return None
        finally:
            conn.close()

    def state(self):
        """(what, the app's answer). what: running, starting, busy (it is there but slow), other, stopped, failed
        or updating (the updater closed it, and opens it again)."""
        answer = self.ask()
        if answer and "stamp" in answer:
            return "running", answer
        code = self.child.poll() if self.child else None
        if self.child and code is None:
            return ("starting" if update.port_free(self.host, self.port) else "busy"), None
        if not update.port_free(self.host, self.port):
            return "other", None
        if self.closed_by_updater():
            return "updating", None
        return ("stopped" if self.child is None or self.asked_to_stop else "failed"), None

    def closed_by_updater(self):
        return bool(self.child) and not self.asked_to_stop and self.child.poll() == UPDATER_CLOSED_IT

    def install_packages(self):
        """What run.bat does, for when the window is opened from its shortcut."""
        quiet = dict(cwd=self.root, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        have = subprocess.run([python(), "-c", "import flask, openpyxl, waitress, pypdf"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, **quiet)
        if have.returncode:
            with open(self.log, "ab") as out:
                subprocess.run([python(), "-m", "pip", "install", "-r", "requirements.txt", "--quiet"], stdout=out,
                               stderr=subprocess.STDOUT, **quiet)

    def start(self, browser=True):
        """Start the app unless it, or anything else, already has the port. The output goes to a file and not to this
        window, so the app carries on when the window is closed."""
        with self._lock:
            if (self.child and self.child.poll() is None) or not update.port_free(self.host, self.port):
                return False
            if os.path.exists(self.log):
                os.replace(self.log, self.log + ".old")
            self.install_packages()
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", JM_LAUNCHER="1")
            if not browser:
                env["JM_NO_BROWSER"] = "1"
            self.asked_to_stop = False
            with open(self.log, "ab") as out:
                self.child = subprocess.Popen([python(), "app.py"], cwd=self.root, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                              stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
            return True

    def stop(self):
        """Ask the app to finish its saves and close, the way the updater does. Never kills it."""
        self.asked_to_stop = True
        try:
            if update.request_stop(self.root, self.host, self.port) and update.port_free(self.host, self.port):
                if self.child:
                    try:
                        self.child.wait(10)
                    except subprocess.TimeoutExpired:
                        pass
                return
        except update.UpdateError:
            self.asked_to_stop = False
            raise update.UpdateError("Job Manager is still saving, so it was left running. Try again in a minute.") from None
        self.asked_to_stop = False
        raise update.UpdateError("Job Manager could not be closed from here. If it has its own command window, close that window.")

    def log_tail(self, size=20000):
        try:
            with open(self.log, "rb") as fh:
                fh.seek(max(0, os.path.getsize(self.log) - size))
                return fh.read().decode("utf-8", "replace").replace("\r\n", "\n")
        except OSError:
            return ""


class OneWindow:
    """Only one of these windows per install. A second one tells the first to come forward, or to start the app, and closes."""

    def __init__(self, folder):
        self.note, self.secret, self.server = os.path.join(folder, "window.json"), secrets.token_hex(16), None

    def tell(self, word):
        """True when a window that is open took the message."""
        try:
            with open(self.note, encoding="utf-8") as fh:
                there = json.load(fh)
            with socket.create_connection(("127.0.0.1", there["port"]), timeout=2) as s:
                s.settimeout(5)
                s.sendall(f"{there['secret']} {word}\n".encode())
                return s.recv(16) == b"ok"
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def listen(self, heard):
        self.server = socket.create_server(("127.0.0.1", 0))
        with open(self.note, "w", encoding="utf-8") as fh:
            json.dump({"port": self.server.getsockname()[1], "secret": self.secret}, fh)
        threading.Thread(target=self._serve, args=(self.server, heard), daemon=True).start()

    def _serve(self, server, heard):
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return                                      # closed
            with conn:
                try:
                    conn.settimeout(2)
                    secret, _, word = conn.recv(200).decode("ascii", "replace").strip().partition(" ")
                    if secrets.compare_digest(secret.encode(), self.secret.encode()) and word in ("show", "start") and heard(word):
                        conn.sendall(b"ok")
                except OSError:
                    pass

    def close(self):
        if self.server:
            self.server.close()


# "Job Manager" on the desktop. A shortcut of that name that isn't ours, such as the silent printing one, is left alone.
# JM_REFRESH: only bring ours up to date, for when Python or this folder moved. One that was deleted stays deleted.
_SHORTCUT = r"""$ErrorActionPreference = 'Stop'
$desk = if ($env:JM_DESKTOP) { $env:JM_DESKTOP } else { [Environment]::GetFolderPath('Desktop') }
$shell = New-Object -ComObject WScript.Shell
foreach ($name in 'Job Manager', 'Job Manager Host') {
  $file = Join-Path $desk "$name.lnk"
  $there = Test-Path $file
  $s = $shell.CreateShortcut($file)
  if ($there -and $s.Arguments -notmatch 'launcher\.py') { continue }
  if ($env:JM_REFRESH -and -not $there) { continue }
  $s.TargetPath = $env:JM_TARGET; $s.Arguments = '"' + $env:JM_SCRIPT + '"'; $s.WorkingDirectory = $env:JM_ROOT
  $s.IconLocation = $env:JM_ICON; $s.Description = 'Starts Job Manager on this PC'; $s.Save()
  break
}"""


def make_shortcut(root, refresh=False):
    env = dict(os.environ, JM_TARGET=python(windowed=True), JM_SCRIPT=os.path.join(root, "launcher.py"), JM_ROOT=root,
               JM_ICON=os.path.join(root, "static", "brand", "jobmanager.ico"), JM_REFRESH="1" if refresh else "")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SHORTCUT], env=env, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    if r.returncode:
        raise update.UpdateError("Windows did not make the shortcut.\n" + r.stdout.decode("utf-8", "replace").strip()[-300:])


def first_shortcut(root, folder):
    """The icon appears by itself the first time this window opens, once. True when it was made now."""
    made = os.path.join(folder, "desktop-icon-made")
    again = os.path.exists(made)
    try:
        make_shortcut(root, refresh=again)
        if not again:
            with open(made, "w", encoding="utf-8"):
                pass
        return not again
    except (update.UpdateError, OSError):                   # the app matters more; it is tried again next time
        return False


# ── The window ────────────────────────────────────────────────────────────────
INK, MUTED, LINE, PAPER, SOFT = "#1B2B2A", "#5A6B69", "#D5DEDC", "#FFFFFF", "#F1F5F4"
TEAL, GREEN, AMBER, RED = "#0F766E", "#2A7430", "#9A5B00", "#B3322B"
STATES = {                                                  # color, heading, what it means
    "running": (GREEN, "Running", "Everyone can use Job Manager."),
    "busy": (AMBER, "Running, slow to answer", "Give it a moment."),
    "starting": (AMBER, "Starting", "This takes a few seconds."),
    "stopped": (RED, "Stopped", "Nobody can use Job Manager until it is started."),
    "failed": (RED, "Stopped by a problem", "The details below say why."),
    "other": (RED, "Can't start", "Another program is using Job Manager's port."),
    "updating": (AMBER, "Updating", "Job Manager opens again by itself."),
}


class Window:
    def __init__(self, tk, host, one):
        from tkinter import messagebox, scrolledtext
        self.tk, self.host, self.one, self.box = tk, host, one, messagebox
        self.events, self.what, self.answer, self.busy, self.closing = queue.Queue(), "starting", None, "", False
        r = self.root = tk.Tk()
        r.title("Job Manager")
        r.configure(bg=PAPER)
        r.resizable(False, False)
        r.protocol("WM_DELETE_WINDOW", self.close)
        brand = os.path.join(host.root, "static", "brand")
        try:
            self.logo = tk.PhotoImage(file=os.path.join(brand, "logo-64.png"))
            if os.name == "nt":
                r.iconbitmap(default=os.path.join(brand, "jobmanager.ico"))
            else:
                r.iconphoto(True, self.logo)
        except tk.TclError:                                 # a missing picture must not keep the app from starting
            self.logo = None
        font = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
        body = tk.Frame(r, bg=PAPER, padx=22, pady=18)
        body.pack(fill="both", expand=True)

        top = tk.Frame(body, bg=PAPER)
        top.pack(fill="x")
        if self.logo:
            tk.Label(top, image=self.logo, bg=PAPER).pack(side="left", padx=(0, 14))
        words = tk.Frame(top, bg=PAPER)
        words.pack(side="left", fill="x")
        self.title = tk.Label(words, text="Job Manager", font=(font, 15, "bold"), bg=PAPER, fg=INK, anchor="w")
        self.title.pack(fill="x")
        self.status = tk.Label(words, font=(font, 11, "bold"), bg=PAPER, anchor="w")
        self.status.pack(fill="x")
        self.hint = tk.Label(body, font=(font, 10), bg=PAPER, fg=MUTED, anchor="w", justify="left", wraplength=440)
        self.hint.pack(fill="x", pady=(10, 12))

        card = tk.Frame(body, bg=SOFT, padx=14, pady=10, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="x")
        tk.Label(card, text="Address for other PCs", font=(font, 9), bg=SOFT, fg=MUTED, anchor="w").pack(fill="x")
        row = tk.Frame(card, bg=SOFT)
        row.pack(fill="x")
        self.addr = tk.Label(row, font=(font, 12, "bold"), bg=SOFT, fg=INK, anchor="w")
        self.addr.pack(side="left", fill="x", expand=True)
        self.font = font
        self.copy = self.button(row, "Copy", self.copy_address)
        self.copy.pack(side="right")

        row = tk.Frame(body, bg=PAPER)
        row.pack(fill="x", pady=(14, 0))
        self.open = self.button(row, "Open Job Manager", lambda: webbrowser.open(host.local_url), main=True)
        self.power = self.button(row, "Stop", self.stop_or_start)
        self.again = self.button(row, "Restart", self.restart)
        for b in (self.open, self.power, self.again):
            b.pack(side="left", padx=(0, 8))
        self.upgrade = self.button(body, "", self.update_app, main=True)

        row = self.foot = tk.Frame(body, bg=PAPER)
        row.pack(fill="x", pady=(12, 0))
        self.more = self.link(row, "Show details", self.details)
        self.more.pack(side="left")
        if os.name == "nt":
            self.icon = self.link(row, "Put the icon on the desktop", self.shortcut)
            self.icon.pack(side="right")
        self.text = scrolledtext.ScrolledText(body, width=72, height=14, font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 9),
                                              bg=SOFT, fg=INK, relief="flat", state="disabled", wrap="word")
        self.show_state()

    def button(self, parent, text, do, main=False):
        return self.tk.Button(parent, text=text, command=do, font=(self.font, 10, "bold" if main else "normal"), relief="flat", bd=0, highlightthickness=0,
                              padx=14, pady=6, cursor="hand2", bg=TEAL if main else "#E2EAE8", fg="#FFFFFF" if main else INK,
                              activebackground="#0B5A54" if main else LINE, activeforeground="#FFFFFF" if main else INK,
                              disabledforeground="#B9D6D3" if main else "#94A3A1")

    def link(self, parent, text, do):
        return self.tk.Button(parent, text=text, command=do, font=(self.font, 9, "underline"), relief="flat", bd=0, padx=0, pady=2,
                              highlightthickness=0, cursor="hand2", bg=PAPER, fg=TEAL, disabledforeground=MUTED, activebackground=PAPER, activeforeground="#0B5A54")

    # Everything slow runs on another thread and comes back through self.events, because only this thread may draw.
    def run(self, start=True):
        self.one.listen(self.heard)
        self.work("Starting", self._first if start else self._settings)
        threading.Thread(target=self._watch, daemon=True).start()
        if os.name == "nt":
            threading.Thread(target=self._icon, daemon=True).start()
        self.root.after(100, self.drain)
        self.root.mainloop()

    def heard(self, word):
        """Another copy was opened. False when this window is about to close for an update, so that one opens instead."""
        if self.closing or self.host.closed_by_updater():
            return False
        self.events.put(("heard", word))
        return True

    def _settings(self):
        self.host.read_settings()

    def _first(self):
        self.host.read_settings()
        self.host.start()

    def _icon(self):
        if first_shortcut(self.host.root, os.path.dirname(self.host.log)):
            self.events.put(("icon", None))

    def _watch(self):
        while not self.closing:
            if not self.busy:
                self.events.put(("state", self.host.state()))
            time.sleep(1)

    def work(self, name, do, then=None):
        if self.busy:
            return
        self.busy = name
        self.show_state()

        def go():
            problem = None
            try:
                do()
            except Exception as e:                          # shown to the person; the window must stay usable
                problem = str(e) or type(e).__name__
            self.events.put(("done", (problem, then, self.host.state())))
        threading.Thread(target=go, daemon=True).start()

    def drain(self):
        while not self.closing:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "state" and not self.busy:
                self.new_state(*value)
            elif kind == "heard":
                self.forward()
                if value == "start":
                    self.work("Starting", self._first)
            elif kind == "icon":
                self.icon.config(text="The Job Manager icon is on your desktop", state="disabled")
            elif kind == "done":
                problem, then, now = value
                self.busy = ""
                self.new_state(*now)
                if self.closing:
                    return
                if problem:
                    self.box.showerror("Job Manager", problem, parent=self.root)
                elif then:
                    then()
        if not self.closing:
            self.root.after(150, self.drain)

    def new_state(self, what, answer):
        failed_now = what == "failed" and self.what != "failed"
        self.what, self.answer = what, answer
        if what == "updating":                              # like the old command window: run.bat opens a new one afterwards
            return self.quit()
        self.show_state()
        if failed_now and not self.text.winfo_ismapped():
            self.details()
        if self.text.winfo_ismapped():
            self.fill()

    def show_state(self):
        color, head, hint = STATES[self.what]
        if self.busy:
            color, head, hint = AMBER, self.busy, "One moment."
        self.status.config(text="\u25CF  " + head, fg=color)
        self.hint.config(text=hint)
        version = (self.answer or {}).get("version")
        self.title.config(text=f"Job Manager {version}" if version else "Job Manager")
        self.addr.config(text=self.host.address or self.host.local_url)
        up, idle = self.what in ("running", "busy"), not self.busy
        def able(yes): return "normal" if yes and idle else "disabled"
        self.open.config(state=able(up))
        self.power.config(text="Stop" if up or self.what == "starting" else "Start", state=able(self.what not in ("starting", "other")))
        self.again.config(state=able(up))
        new = (self.answer or {}).get("update") if (self.answer or {}).get("can_update") is True else None
        if new and self.what == "running" and idle:
            self.upgrade.config(text=f"Update to {new['version']}")
            self.upgrade.pack(fill="x", pady=(12, 0), before=self.foot)
        else:
            self.upgrade.pack_forget()

    def fill(self):
        text = self.host.log_tail() or "Nothing yet. If Job Manager was started another way, its messages are in that window."
        if text != getattr(self, "shown", None):
            self.shown = text
            self.text.config(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("end", text)
            self.text.config(state="disabled")
            self.text.see("end")

    def details(self):
        if self.text.winfo_ismapped():
            self.text.pack_forget()
            self.more.config(text="Show details")
        else:
            self.text.pack(fill="both", expand=True, pady=(10, 0))
            self.more.config(text="Hide details")
            self.fill()

    def copy_address(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.addr.cget("text"))
        self.copy.config(text="Copied")
        self.root.after(1500, lambda: self.copy.config(text="Copy"))

    def stop_or_start(self):
        if self.what not in ("running", "busy"):
            self.work("Starting", self._first)
        elif self.box.askokcancel("Job Manager", "Stop Job Manager for everyone? Saves that are running finish first.", parent=self.root):
            self.work("Stopping", self.host.stop)

    def restart(self):
        def again():
            self.host.stop()
            self.host.read_settings()                       # config.ini may be why
            self.host.start(browser=False)
        if self.box.askokcancel("Job Manager", "Restart Job Manager? Everyone is disconnected for a few seconds.", parent=self.root):
            self.work("Restarting", again)

    def update_app(self):
        def go():
            if not self.host.ask("POST", "/api/host/update", "{}"):
                raise update.UpdateError("The update window did not open. Open update.bat in the Job Manager folder.")
        self.work("Opening the update", go)

    def shortcut(self):
        self.work("Making the shortcut", lambda: make_shortcut(self.host.root),
                  lambda: self.box.showinfo("Job Manager", "The Job Manager icon is on the desktop. Use it to start Job Manager.", parent=self.root))

    def forward(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def close(self):
        if self.busy:
            return self.box.showinfo("Job Manager", f"{self.busy}. Try again when it is done.", parent=self.root)
        if self.what not in ("running", "busy", "starting"):
            return self.quit()
        answer = self.box.askyesnocancel("Job Manager", "Also stop Job Manager for everyone?\n\n"
                                         "Yes: stop it and close this window.\nNo: close this window. Job Manager keeps running.", parent=self.root)
        if answer:
            self.work("Stopping", self.host.stop, self.quit)
        elif answer is False:
            self.quit()

    def quit(self):
        self.closing = True
        self.one.close()
        self.root.destroy()


def from_run_bat(one):
    """run.bat calls this from its command window. 0 when a window has taken over; 1 sends run.bat back to the old way."""
    if one.tell("start"):
        return 0
    try:
        import tkinter
        tkinter.Tk().destroy()
    except Exception as e:                                  # Python without tkinter, or nowhere to draw
        print(f"The Job Manager window can't open here ({e}). Starting without it.")
        return 1
    p = subprocess.Popen([python(windowed=True), os.path.join(ROOT, "launcher.py")], cwd=ROOT, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    deadline = time.time() + 20
    while time.time() < deadline and p.poll() is None:
        if one.tell("show"):
            return 0
        time.sleep(0.2)
    if p.poll() is None:
        p.kill()
        p.wait()
    print("The Job Manager window did not open. Starting without it.")
    return 1


def main(args):
    folder = own_folder(ROOT)
    one = OneWindow(folder)
    if "--from-run" in args:
        return from_run_bat(one)
    if one.tell("show"):
        return 0
    import tkinter
    if os.name == "nt":
        import ctypes
        try:                                                # its own taskbar icon, and sharp text on scaled screens
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("StarPort.JobManager.Host")
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    Window(tkinter, Host(ROOT, folder), one).run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
