# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec для трей-приложения Homestream-сервера (Windows).

Сборка: pyinstaller homestream-server.spec --noconfirm --distpath build/dist --workpath build/work
ffmpeg кладётся рядом после сборки (см. build.ps1).
"""
import os

WIN = SPECPATH
SERVER = os.path.abspath(os.path.join(WIN, "..", "server"))
ICON = os.path.abspath(os.path.join(WIN, "..", "desktop", "src-tauri", "icons", "icon.ico"))

a = Analysis(
    [os.path.join(WIN, "tray_server.py")],
    pathex=[SERVER, WIN],
    binaries=[],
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