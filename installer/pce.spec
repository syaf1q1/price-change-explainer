# PyInstaller build of the program folder. Run from the repo root:
#   pyinstaller installer/pce.spec --noconfirm
# Output: dist/PriceChangeExplainer/  (then installer/setup.iss packs it into one Setup .exe)
# Bundles Python and every library; adds the page templates, prompts and the small sample data.
# Never bundles .env, keys, logs, tests or the full company data.
from pathlib import Path

root = Path(SPECPATH).parent
datas = [
    (str(root / "src" / "pce" / "templates"), "pce/templates"),
    (str(root / "src" / "pce" / "static"), "pce/static"),
    (str(root / "prompts"), "prompts"),
    (str(root / "sample_data" / "exports"), "sample_data/exports"),
    (str(root / "sample_data" / "company_files"), "sample_data/company_files"),
    (str(root / "LICENSE"), "."),
]

a = Analysis(
    [str(root / "installer" / "launcher.py")],
    pathex=[str(root / "src")],
    datas=datas,
    hiddenimports=["waitress", "openpyxl", "tkinter", "tkinter.filedialog"],
    excludes=["pytest", "PyInstaller", "matplotlib", "numpy", "pandas"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PriceChangeExplainer", console=True,
          icon=None, version=None)
coll = COLLECT(exe, a.binaries, a.datas, name="PriceChangeExplainer")
