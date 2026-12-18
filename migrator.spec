# -*- mode: python ; coding: utf-8 -*-
"""Especificación PyInstaller para generar ID3000_Inspire_Migrator.exe (archivo único Windows)."""

from pathlib import Path

ROOT = Path(SPECPATH)

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "config" / "default_mapping.json"), "config"),
        (str(ROOT / "assets" / "app_icon.ico"), "assets"),
    ],
    hiddenimports=[
        "tkinter",
        "tkinter.ttk",
        "tkinter.filedialog",
        "tkinter.messagebox",
        "tkinter.simpledialog",
        "xml.dom.minidom",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "unittest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ID3000_Inspire_Migrator",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "assets" / "app_icon.ico"),
    version=str(ROOT / "scripts" / "version_info.txt"),
)
