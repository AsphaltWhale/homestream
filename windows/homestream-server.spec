# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec для трей-приложения Homestream-сервера (Windows).

Сборка: pyinstaller homestream-server.spec --noconfirm --distpath build/dist --workpath build/work
ffmpeg кладётся рядом после сборки (см. build.ps1).
"""
import os
import sys

WIN = SPECPATH
SERVER = os.path.abspath(os.path.join(WIN, "..", "server"))
ICON = os.path.abspath(os.path.join(WIN, "..", "desktop", "src-tauri", "icons", "icon.ico"))

# Python 3.15 Windows installs ship abi3t-compat\python3t.dll — a small shim
# that lets stable interpreters load abi3t-built extension wheels (e.g. the
# _ffi.pyd inside argon2-cffi-bindings 26.x, which links python3t.dll). The
# venv resolves it from the base install, but a frozen app must carry it:
# without it the exe dies with "DLL load failed while importing _ffi" on any
# machine that has no system-wide Python 3.15.
_base_dir = os.path.dirname(getattr(sys, "_base_executable", sys.executable))
_abi3t_shim = os.path.join(_base_dir, "abi3t-compat", "python3t.dll")
EXTRA_BINARIES = []
if os.path.isfile(_abi3t_shim):
    EXTRA_BINARIES.append((_abi3t_shim, "."))
else:
    print(f"WARNING: abi3t shim not found at {_abi3t_shim} — abi3t wheels "
          f"(argon2-cffi-bindings) may not load in the frozen app")

a = Analysis(
    [os.path.join(WIN, "tray_server.py")],
    pathex=[SERVER, WIN],
    binaries=EXTRA_BINARIES,
    datas=[(ICON, ".")],
    hiddenimports=[
        # uvicorn (вызывается программно, часть импортов отложенная)
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.http.httptools_impl",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.protocols.websockets.wsproto_impl",
        "uvicorn.protocols.websockets.websockets_impl",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "uvicorn.lifespan.off",
        # зависимости сервера
        "argon2",
        "mutagen",
        "jwt",
        "multipart",
        "httpx",
        "sqlalchemy",
        "pydantic_settings",
        # серверные модули метаданных: диспетчер и оба провайдера подключаются
        # из функций (library.py / metadata.py) — гарантируем попадание в сборку
        "app.metadata",
        "app.metadata_deezer",
        # трей
        "pystray._win32",
        "PIL",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="HomestreamServer",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="HomestreamServer",
)