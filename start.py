"""Guided setup, fictional draw and optional read-only connection check."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT/"skills/construction-draw/scripts"
sys.path.insert(0, str(SCRIPTS))
import importlib.util


def private_python():
    home = Path(os.environ.get("CONSTRUCTION_DRAW_HOME") or Path.home()/".construction-draw")
    return str(home/"python"/("Scripts/python.exe" if os.name=="nt" else "bin/python3"))


def missing_packages():
    if sys.version_info < (3,10):
        return "Python 3.10 or newer"
    return ", ".join(name for name in ("openpyxl","reportlab","pypdf","pypdfium2","PIL")
                     if importlib.util.find_spec(name) is None)

SAMPLE = ROOT/"examples/internal-rehab/files/invoices/Example Lights L-24.pdf"


def works(args, match=""):
    try:
        result = subprocess.run(args,capture_output=True,timeout=20)
        return result.returncode == 0 and (not match or match in result.stdout.decode(errors="replace").splitlines())
    except (OSError, subprocess.SubprocessError):
        return False


def diagnose():
    print("1. Python",sys.version.split()[0])
    missing = missing_packages()
    if missing:
        print("Missing",missing)
        print("Use Python 3.10 or newer and run start.py --install to set up the private environment.")
        return False
    try:
        from documents import office_app
        from scan_ocr import engine
    except Exception as exc:
        print("Dependency load failed.",type(exc).__name__,"Run start.py --install.")
        return False
    print("2. Python packages available")
    office, ocr = office_app(), engine()
    has_office = bool(office and works([office,"--version"]))
    has_ocr = bool(ocr and works([ocr,"--list-langs"],"eng"))
    print("3. LibreOffice", "available" if has_office else "missing or unusable. Install LibreOffice Calc for verified spreadsheets.")
    print("4. OCR", "available" if has_ocr else "unavailable. Install Tesseract with English for scan suggestions.")
    if not (has_office and has_ocr):
        advice = {"darwin":"brew install --cask libreoffice  /  brew install tesseract",
                  "win32":"Install LibreOffice and Tesseract-OCR with English under Program Files."}
        print(advice.get(sys.platform,"Debian or Ubuntu packages: libreoffice-calc tesseract-ocr tesseract-ocr-eng"))
    return has_office and has_ocr


def demo(parent=None):
    from draw import Job
    from handoff import delivery
    parent = Path(parent or tempfile.gettempdir()).resolve()
    if parent.is_relative_to(ROOT) or any((p/".git").exists() for p in (parent,*parent.parents)):
        raise ValueError("Choose an existing output folder outside Git.")
    folder = Path(tempfile.mkdtemp(prefix="Maple-Demo-",dir=parent))
    project = folder/"construction-loan"
    print("Fictional working folder",folder,flush=True)
    source = ROOT/"examples/construction-loan"
    approved = json.loads((ROOT/"tools/reviewed-assets.json").read_text())
    for name,digest in approved.items():
        if not name.startswith("examples/construction-loan/"):
            continue
        path = ROOT/name
        if not path.resolve().is_relative_to(source.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError("Example changed. Use a clean copy.")
        target = project/path.relative_to(source)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,target)
    job = Job(project,2)
    print(job.report())
    print(job.build())
    if not job.ok:
        return 1
    print(delivery(job))
    print("Check the $173,000 lender request, $12,000 equity contribution and equity proof reminder.")
    print("Open",job.dir/"out"/"READ_FIRST.txt")
    return 0


def connections(config):
    from sources import READERS
    specs = json.loads(Path(config).read_text(encoding="utf-8"))
    if not isinstance(specs,dict) or set(specs)!={"drive","gmail","dropbox"} or not all(
            isinstance(v,str) and v.strip() for v in specs.values()):
        raise ValueError("Use one dedicated fictional test scope per service.")
    expected = SAMPLE.read_bytes()
    if hashlib.sha256(expected).hexdigest()!=json.loads(
            (ROOT/"tools/reviewed-assets.json").read_text())[SAMPLE.relative_to(ROOT).as_posix()]:
        raise ValueError("Fictional test PDF changed")
    failed = False
    for name,scope in specs.items():
        try:
            items = iter(READERS[name](scope))
            item = next(items,None)
            if item is None or item[2]!=expected or next(items,None) is not None:
                raise ValueError("Unexpected test scope")
            print(name,"verified one identical fictional PDF")
        except Exception as error:
            failed = True
            print(name,"not verified.",type(error).__name__,"Check the test scope and read-only access.")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check",action="store_true")
    mode.add_argument("--install",action="store_true")
    mode.add_argument("--demo",action="store_true")
    mode.add_argument("--connections",metavar="TEST_SCOPES")
    parser.add_argument("--output",help="existing parent folder for the demo")
    args = parser.parse_args()
    if args.install:
        import install
        result = install.main()
        return result or subprocess.call([private_python(),str(Path(__file__).resolve()),"--check"])
    mine = private_python()
    if Path(mine).is_file() and Path(sys.prefix).resolve() != Path(mine).parent.parent.resolve() and not os.getenv("CONSTRUCTION_DRAW_READY"):
        return subprocess.call([mine,str(Path(__file__).resolve()),*sys.argv[1:]],
                               env=dict(os.environ,CONSTRUCTION_DRAW_READY="1"))
    if args.connections:
        return connections(args.connections)
    complete = diagnose()
    if args.check:
        return 0 if complete else 1
    if args.demo:
        return 2 if missing_packages() else demo(args.output)
    if not sys.stdin.isatty():
        return 0 if complete else 1
    print("Choose 1 to install Python packages and check public forms online, 2 to build the offline demo, or Enter to exit.")
    answer = input("Choice: ").strip()
    if answer=="1":
        return subprocess.call([sys.executable,str(Path(__file__).resolve()),"--install"])
    if answer=="2" and not missing_packages():
        return demo(args.output)
    return 0 if complete else 1


if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Setup or demo could not finish.",type(exc).__name__,"See docs/troubleshooting.md.")
        sys.exit(2)
