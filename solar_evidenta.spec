# PyInstaller — construiește dist/SolarEvidenta/SolarEvidenta.exe
# Rulează:  pyinstaller solar_evidenta.spec --noconfirm
a = Analysis(
    ["solar_evidenta/__main__.py"],
    pathex=["."],
    datas=[("assets/icon.ico", "assets")],
    hiddenimports=["keyring.backends.Windows"],
    excludes=["tkinter", "matplotlib", "numpy", "pandas"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="SolarEvidenta",
    icon="assets/icon.ico",
    console=False,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="SolarEvidenta")
