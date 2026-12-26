# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from runpy import run_path

from PyInstaller.config import CONF

root = Path(SPECPATH)
omblepy = root / "omblepy"
if not all(path.is_file() for path in (
    omblepy / "omblepy.py",
    omblepy / "sharedDriver.py",
    omblepy / "deviceSpecific" / "hem-7600t.py",
)):
    raise SystemExit("Initialize the Omblepy submodule before building.")

guide_dir = Path(CONF["workpath"]) / "help"
guide_dir.mkdir(parents=True, exist_ok=True)
guide_pdf = guide_dir / "user_guide.pdf"
guide_zip = guide_dir / "user_guide.zip"
run_path(str(root / "tools" / "update_user_guide.py"))["update"](
    root / "user_guides" / "Mea_Tabula_User_Guide_Sections_1-15_Updated.pdf",
    root / "user_guides" / "help_updates.md",
    guide_pdf,
)
run_path(str(root / "tools" / "build_help.py"))["build"](guide_pdf, guide_zip)

omblepy_data = [
    (str(omblepy / "omblepy.py"), "omblepy"),
    (str(omblepy / "sharedDriver.py"), "omblepy"),
]
omblepy_data.extend(
    (str(driver), str(Path("omblepy") / "deviceSpecific"))
    for driver in sorted((omblepy / "deviceSpecific").glob("*.py"))
)
app_assets = [
    (str(root / "bp_app" / "assets" / name), str(Path("bp_app") / "assets"))
    for name in (
        "report_logo.png", "arm.png", "heart.png", "audiocheck.net_pinknoise.wav",
        "mea_tabula_dashboard.png", "mea_tabula_application_icon.png", "app_version.txt",
    )
]
app_assets.append((str(guide_zip), str(Path("bp_app") / "assets")))

app = Analysis(
    [str(root / "bp_test_display.py")],
    pathex=[str(root)],
    datas=omblepy_data + app_assets,
)
worker = Analysis(
    [str(root / "bp_omblepy_worker.py")],
    pathex=[str(root)],
    hiddenimports=["bleak", "terminaltables", "sqlite3"],
)

app_exe = EXE(
    PYZ(app.pure),
    app.scripts,
    [],
    exclude_binaries=True,
    name="MeaTabularBP",
    console=False,
    icon=str(root / "bp_app" / "assets" / "mea_tabula_application_icon.ico"),
)
worker_exe = EXE(
    PYZ(worker.pure),
    worker.scripts,
    [],
    exclude_binaries=True,
    name="OmblepyWorker",
    console=True,
)
collection = COLLECT(
    app_exe,
    worker_exe,
    app.binaries,
    worker.binaries,
    app.datas,
    worker.datas,
    name="MeaTabularBP",
)
