"""Homestream Windows tray app / service entrypoint.

Two modes of the same PyInstaller exe:

  HomestreamServer.exe            Tray app (default). Manages the
                                  HomestreamServer Windows service: shows
                                  its status, opens the web UI, restarts
                                  and stops it (tray right-click -> Exit
                                  stops the service), and checks GitHub
                                  Releases for updates (M8): "Проверить
                                  обновления…" downloads the new setup and
                                  hands the upgrade over to it.
  HomestreamServer.exe --server   Run the HTTP server in the foreground.
                                  This is what the Windows service runs
                                  (via the WinSW wrapper); also handy for
                                  debugging.

Configuration lives in %ProgramData%\\Homestream\\config.json (installed
scenario: the service runs as LocalSystem, which has its own empty
%LOCALAPPDATA%), or %LOCALAPPDATA%\\Homestream\\config.json for dev runs
without the installer:

  {
    "music_dir": "D:\\Music",
    "data_dir": "%ProgramData%\\Homestream\\data",
    "host": "127.0.0.1",
    "port": 8000,
    "admin_user": "admin",
    "admin_password": "..."
  }

Maintenance commands (the windowless exe surfaces the result in a message
box):  HomestreamServer.exe reset-password <user> <password>
                        create-user <user> <password> [--role admin|user]
                        rescan  |  init-db

Service control goes through net.exe/sc.exe. The installer grants
Authenticated Users start/stop/query rights on the service security
descriptor, so the tray needs no elevation for everyday use. If the
service is missing (dev run without the installer), the tray falls back
to spawning the server as a child process.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import MutableMapping
from pathlib import Path

SERVICE_NAME = "HomestreamServer"
CREATE_NO_WINDOW = 0x08000000  # DETACHED_PROCESS | CREATE_NO_WINDOW

# M8 updater: the tray checks GitHub Releases directly (the installed server
# may be older than the check itself) and offers to run the new setup.
REPO_API = "https://api.github.com/repos/AsphaltWhale/homestream/releases/latest"
RELEASES_PAGE = "https://github.com/AsphaltWhale/homestream/releases"

DEFAULTS = {
    "host": "127.0.0.1",
    "port": 8000,
    "admin_user": "admin",
    "music_dir": "",
    "data_dir": "",
    "admin_password": "",
}


def app_dir() -> Path:
    """Directory of the exe (frozen) or of this file (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def base_dir() -> Path:
    """Config/data root.

    Installed scenario: the installer writes %ProgramData%\\Homestream\\config.json
    and the service runs as LocalSystem, whose %LOCALAPPDATA% points into the
    system profile — so the machine-wide config wins whenever it exists. Dev
    runs without the installer fall back to the user profile.
    """
    machine = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Homestream"
    if (machine / "config.json").exists():
        return machine
    user = Path(os.environ["LOCALAPPDATA"]) / "Homestream"
    try:
        user.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return user


def config_path() -> Path:
    return base_dir() / "config.json"


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    path = config_path()
    if path.exists():
        try:
            cfg.update(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            print(f"config error: {exc}", file=sys.stderr)
    if not cfg["data_dir"]:
        cfg["data_dir"] = str(base_dir() / "data")
    return cfg


def health_url(cfg: dict) -> str:
    return f"http://{cfg['host']}:{cfg['port']}/api/health"


def probe(timeout: float = 2.0) -> bool:
    """True when the HTTP server answers /api/health."""
    try:
        with urllib.request.urlopen(health_url(load_config()), timeout=timeout) as resp:
            return resp.status == 200
    except OSError:
        return False


# --------------------------------------------------------------------------
# Updates (M8): GitHub Releases -> download the new setup -> run it
# --------------------------------------------------------------------------

def installed_version() -> str | None:
    """Version of this installation, or None when unknown (dev run).

    The installer writes version.txt next to the exe; the registry key it
    maintains (DisplayVersion, 64-bit machine-wide view) is the fallback.
    """
    try:
        vf = app_dir() / "version.txt"
        if vf.exists():
            v = vf.read_text(encoding="utf-8").strip()
            if v:
                return v
    except OSError:
        pass
    try:
        import winreg

        key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            v, _ = winreg.QueryValueEx(key, "DisplayVersion")
            return str(v).strip() or None
    except OSError:
        return None


def version_tuple(text: str | None) -> tuple[int, ...]:
    """'v1.2.3' -> (1, 2, 3); missing/odd values sort as 0."""
    parts = []
    for chunk in (text or "").strip().lstrip("vV").split("."):
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def _github_latest(timeout: float = 10.0) -> dict:
    req = urllib.request.Request(
        REPO_API,
        headers={
            "User-Agent": f"Homestream/{installed_version() or 'tray'}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download(url: str, dest: Path, on_progress=None) -> None:
    """Stream a release asset to disk; on_progress(done_bytes, total|0)."""
    req = urllib.request.Request(url, headers={"User-Agent": "Homestream/tray"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if on_progress:
                on_progress(done, total)


def _run_elevated(path: str, params: str = "") -> bool:
    """Launch a requireAdministrator exe (UAC prompt), fallback to startfile."""
    try:
        import ctypes

        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", path, params or None, None, 1)
        if int(rc) > 32:
            return True
    except OSError:
        pass
    try:
        os.startfile(path)  # type: ignore[attr-defined] — Windows only
        return True
    except OSError:
        return False


def check_updates(icon, cfg: dict) -> None:
    """Tray menu action: check GitHub, offer to install, hand over to setup.

    Runs in a worker thread (icon.title is updated for feedback). On success
    the tray exits right after spawning the installer — the setup replaces
    the exe and re-registers the service itself, and a running tray would
    lock the files.
    """
    import tempfile

    def work():
        icon.title = "Homestream — проверка обновлений…"
        try:
            data = _github_latest()
        except Exception as exc:  # noqa: BLE001 — offline tray must not crash
            _message_box(
                f"Не удалось проверить обновления: {exc}\n\n"
                f"Релизы: {RELEASES_PAGE}",
                "Homestream — обновления",
            )
            icon.title = "Homestream"
            return

        cur = installed_version()
        tag = str(data.get("tag_name") or "")
        if cur is None:
            _message_box(
                "Не удалось определить установленную версию (запуск без установщика?).\n\n"
                f"Последний релиз: {tag or RELEASES_PAGE}\n{RELEASES_PAGE}",
                "Homestream — обновления",
            )
            webbrowser.open(RELEASES_PAGE)
            icon.title = "Homestream"
            return
        if version_tuple(tag) <= version_tuple(cur):
            _message_box(f"У вас последняя версия ({cur}).", "Homestream — обновления")
            icon.title = "Homestream"
            return

        asset = next(
            (a for a in data.get("assets") or []
             if str(a.get("name", "")).endswith("-x64-setup.exe")),
            None,
        )
        if not asset or not asset.get("browser_download_url"):
            _message_box(
                f"В релизе {tag} нет Windows-установщика.\n{asset and RELEASES_PAGE}",
                "Homestream — обновления",
            )
            icon.title = "Homestream"
            return

        import ctypes

        ans = ctypes.windll.user32.MessageBoxW(
            0,
            f"Доступна версия {tag} (установлена {cur}).\n"
            "Скачать и установить сейчас? (~60 МБ, сервер ненадолго остановится)",
            "Homestream — обновления",
            0x24,  # MB_ICONQUESTION | MB_YESNO
        )
        if ans != 6:  # IDYES
            icon.title = "Homestream"
            return

        dest = Path(tempfile.gettempdir()) / str(asset["name"])

        def progress(done: int, total: int) -> None:
            if total:
                icon.title = f"Homestream — загрузка {done * 100 // total}%"
            else:
                icon.title = f"Homestream — загружено {done // (1 << 20)} МБ"

        try:
            _download(str(asset["browser_download_url"]), dest, progress)
        except Exception as exc:  # noqa: BLE001
            dest.unlink(missing_ok=True)
            _message_box(f"Не удалось скачать установщик: {exc}", "Homestream — обновления")
            icon.title = "Homestream"
            return

        icon.title = "Homestream — запуск установщика…"
        # hand the current music folder to the setup so the upgrade wizard
        # comes pre-filled (Windows paths never contain a quote character)
        music = str(cfg.get("music_dir") or "")
        params = f'/MUSICDIR:"{music}"' if music else ""
        if not _run_elevated(str(dest), params):
            _message_box(
                "Не удалось запустить установщик автоматически.\n"
                f"Файл сохранён: {dest}",
                "Homestream — обновления",
            )
            return
        # let the UAC prompt + setup startup get going, then get out of the
        # way: the installer stops the service and replaces the exe itself
        time.sleep(3.0)
        icon.stop()

    threading.Thread(target=work, daemon=True).start()


# --------------------------------------------------------------------------
# Server mode (what the Windows service runs)
# --------------------------------------------------------------------------

def _apply_config_env(cfg: dict, env: MutableMapping[str, str] | None = None) -> None:
    """Export config.json values as HS_* settings; put bundled ffmpeg on PATH."""
    target: MutableMapping[str, str] = os.environ if env is None else env
    target["HS_MUSIC_DIR"] = str(cfg["music_dir"])
    target["HS_DATA_DIR"] = str(cfg["data_dir"])
    target["HS_ADMIN_USER"] = str(cfg["admin_user"])
    target["HS_ADMIN_PASSWORD"] = str(cfg["admin_password"])
    # ffmpeg shipped next to the exe (optional directory "ffmpeg")
    ffmpeg_dir = app_dir() / "ffmpeg"
    if ffmpeg_dir.is_dir():
        target["PATH"] = str(ffmpeg_dir) + os.pathsep + target.get("PATH", "")


def _ensure_app_importable() -> None:
    """Dev runs from windows/: make the server/ package importable."""
    if not getattr(sys, "frozen", False):
        server_dir = app_dir().parent / "server"
        if (server_dir / "app").is_dir() and str(server_dir) not in sys.path:
            sys.path.insert(0, str(server_dir))


def server_mode() -> None:
    """Headless, stdout-logging server start — the service payload."""
    cfg = load_config()
    if not cfg["music_dir"]:
        print("config error: music_dir is empty (run the installer or set "
              "%ProgramData%\\Homestream\\config.json)", file=sys.stderr)
        sys.exit(2)
    _apply_config_env(cfg)
    Path(cfg["data_dir"]).mkdir(parents=True, exist_ok=True)

    import uvicorn
    from app.main import app

    uvicorn.run(app, host=str(cfg["host"]), port=int(cfg["port"]), log_level="warning")


# --------------------------------------------------------------------------
# Service control (net.exe/sc.exe; rights granted to Authenticated Users)
# --------------------------------------------------------------------------

def _run_silent(cmd: list[str], timeout: int = 90) -> int:
    """Run a command without a console window; return the exit code."""
    try:
        done = subprocess.run(
            cmd,
            creationflags=CREATE_NO_WINDOW,
            capture_output=True,
            timeout=timeout,
        )
        return done.returncode
    except (OSError, subprocess.TimeoutExpired):
        return -1


def service_exists() -> bool:
    # sc query exits 0 when the service exists, 1060 when it does not.
    return _run_silent(["sc", "query", SERVICE_NAME], timeout=15) == 0


def start_service(wait: float = 30.0) -> bool:
    """Start the service and wait until /api/health answers."""
    _run_silent(["net", "start", SERVICE_NAME])
    deadline = time.time() + wait
    while time.time() < deadline:
        if probe():
            return True
        time.sleep(1.0)
    return probe()


def stop_service(wait: float = 30.0) -> bool:
    """Stop the service and wait until it is really stopped."""
    _run_silent(["net", "stop", SERVICE_NAME])
    deadline = time.time() + wait
    while time.time() < deadline:
        if not probe():
            return True
        time.sleep(1.0)
    return not probe()


def restart_service(wait: float = 45.0) -> bool:
    stop_service(wait=min(wait, 30))
    return start_service(wait=wait)


# --------------------------------------------------------------------------
# Tray mode
# --------------------------------------------------------------------------

def _load_icon():
    """Tray icon: icon.ico next to the exe, then the bundled one."""
    ico = app_dir() / "icon.ico"
    if not ico.exists():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = Path(meipass) / "icon.ico"
            if cand.exists():
                ico = cand
    if ico.exists():
        from PIL import Image

        return Image.open(str(ico))
    # Fallback: draw a simple "play" tile so the tray always has an icon.
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (24, 24, 27, 255))
    draw = ImageDraw.Draw(img)
    draw.polygon([(24, 16), (24, 48), (50, 32)], fill=(233, 69, 96, 255))
    return img


def _message_box(text: str, title: str = "Homestream") -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(0, text, title, 0x40)  # MB_ICONINFORMATION


def tray_mode() -> None:
    import pystray
    from pystray import Menu, MenuItem

    cfg = load_config()
    url = f"http://{cfg['host']}:{cfg['port']}"

    # Single instance: a second launch just opens the web UI.
    import ctypes

    _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, True, "HomestreamServerTraySingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        webbrowser.open(url)
        return

    state: dict[str, object] = {"service": service_exists(), "child": None}

    def open_web() -> None:
        webbrowser.open(url)

    def _kill_child() -> None:
        proc = state["child"]
        state["child"] = None
        if isinstance(proc, subprocess.Popen):
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _spawn_child() -> subprocess.Popen | None:
        """Dev fallback: run the server as a child process (no service)."""
        env = dict(os.environ)
        _apply_config_env(cfg, env)
        Path(cfg["data_dir"]).mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(
            [str(Path(sys.executable)), "--server"],
            creationflags=CREATE_NO_WINDOW,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        state["child"] = proc
        return proc

    def _wait_healthy(timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if probe():
                return True
            time.sleep(1.0)
        return probe()

    def restart_server() -> None:
        def work():
            icon.title = "Homestream — перезапуск…"
            if state["service"]:
                ok = restart_service()
            else:
                _kill_child()
                _spawn_child()
                ok = _wait_healthy(45)
            icon.title = f"Homestream — {url}" if ok else "Homestream — сервер не ответил (см. logs)"
        threading.Thread(target=work, daemon=True).start()

    def quit_app() -> None:
        def work():
            if state["service"]:
                stop_service()
            else:
                _kill_child()
            icon.stop()
        threading.Thread(target=work, daemon=True).start()

    icon = pystray.Icon(
        "homestream",
        _load_icon(),
        "Homestream — запуск…",
        Menu(
            MenuItem("Открыть веб-интерфейс", lambda: open_web(), default=True),
            MenuItem("Перезапустить сервер", lambda: restart_server()),
            MenuItem("Проверить обновления…", lambda: check_updates(icon, cfg)),
            Menu.SEPARATOR,
            MenuItem("Выход", lambda: quit_app()),
        ),
    )

    def monitor():
        # Make sure the server is up, then keep the tooltip status fresh.
        if state["service"]:
            if not probe():
                start_service()
        else:
            if not probe():
                _spawn_child()
        _wait_healthy(60)
        while True:
            time.sleep(5.0)
            if probe():
                icon.title = f"Homestream — {url}"
            elif state["service"]:
                icon.title = "Homestream — сервер остановлен"
            else:
                icon.title = "Homestream — сервер не запущен"

    threading.Thread(target=monitor, daemon=True).start()
    icon.run()


CLI_COMMANDS = ("init-db", "create-user", "reset-password", "rescan")


def cli_mode(argv: list[str]) -> int:
    """Maintenance command (reset-password, rescan, ...).

    The exe is windowless, so the CLI output is captured and surfaced in a
    message box; it is also echoed for terminal (dev) runs.
    """
    import contextlib
    import io

    _ensure_app_importable()
    _apply_config_env(load_config())
    from app.cli import main as cli_main

    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            cli_main(argv)
    except SystemExit as exc:
        code = 0 if exc.code is None else (exc.code if isinstance(exc.code, int) else 1)
    except Exception as exc:  # noqa: BLE001 — every failure must reach the user
        err.write(f"{exc}\n")
        code = 1
    text = (out.getvalue() + err.getvalue()).strip() or ("OK" if code == 0 else f"Ошибка (код {code})")
    print(text)
    if code:
        print(text, file=sys.stderr)
    _message_box(text, f"Homestream — {argv[0]}")
    return code


def main() -> None:
    if len(sys.argv) > 1:
        if sys.argv[1] == "--server":
            server_mode()
            return
        if sys.argv[1] in CLI_COMMANDS:
            sys.exit(cli_mode(sys.argv[1:]))
    try:
        tray_mode()
    except ImportError as exc:
        # Dev fallback without pystray: behave like --server.
        print(f"tray unavailable ({exc}) — running as server", file=sys.stderr)
        server_mode()


if __name__ == "__main__":
    main()