# PyInstaller spec: build on Windows with  pyinstaller installer/PriceChangeExplainer.spec
# Bundles the Python runtime, all libraries, the web page templates, the prompts and the
# small sample data. It never bundles .env, logs, keys or the full company data.
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "installer" / "run_pce.py")],
    pathex=[str(root / "src")],
    datas=[
        (str(root / "src" / "pce" / "templates"), "pce/templates"),
        (str(root / "prompts"), "prompts"),
        (str(root / "sample_data" / "exports"), "sample_data/exports"),
        (str(root / "sample_data" / "company_files"), "sample_data/company_files"),
        (str(root / "LICENSE"), "."),
    ],
    hiddenimports=["pce.fake_model"],
    excludes=["pytest", "matplotlib", "pandas", "numpy"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PriceChangeExplainer", console=True,
          icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PriceChangeExplainer", upx=False)
