#!/usr/bin/env python3
"""Set up once: python3 install.py

It makes a private Python in ~/.construction-draw, adds the parts the tool needs, and checks the forms against
their official sources. It changes nothing else on the computer. Run it again at any time.
"""
import glob
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True


def version(python):
    try:
        out = subprocess.check_output([python, "-c", "import sys, venv, ensurepip; print('%d %d' % sys.version_info[:2])"], stderr=subprocess.DEVNULL)
        return tuple(int(x) for x in out.split())
    except (OSError, ValueError, subprocess.CalledProcessError):
        return (0, 0)


def find_python():
    """This Python if it is new enough. Otherwise any newer one on the computer."""
    names = ["python3.%d" % n for n in range(14, 9, -1)] + ["python3", "python"]
    places = [sys.executable] + [shutil.which(n) for n in names]
    for folder in ("/opt/homebrew/bin", "/usr/local/bin", "/Library/Frameworks/Python.framework/Versions/*/bin", os.path.expanduser("~/AppData/Local/Programs/Python/Python3*")):
        for n in names + ["python.exe"]:
            places += glob.glob(os.path.join(folder, n))
    return next((p for p in places if p and version(p) >= (3, 10)), None)


MINE = "made-by-construction-draw"


def main():
    os.environ["CONSTRUCTION_DRAW_READY"] = "1"
    home = os.environ.get("CONSTRUCTION_DRAW_HOME") or os.path.join(os.path.expanduser("~"), ".construction-draw")
    folder = os.path.join(home, "python")
    mine = os.path.join(folder, "Scripts", "python.exe") if os.name == "nt" else os.path.join(folder, "bin", "python3")
    if version(mine) < (3, 10):
        python = find_python()
        if not python:
            print("STOP: this computer has no Python 3.10 or later.\nGet it from https://www.python.org/downloads/ and install it. Then run this again.")
            return 2
        if os.path.isdir(folder) and os.listdir(folder) and not os.path.exists(os.path.join(folder, MINE)):
            print("STOP: %s has files that this tool did not make. Move them, or set CONSTRUCTION_DRAW_HOME to another folder. Then run this again." % folder)
            return 2
        print("1 of 3. Making a private Python in %s" % folder)
        if subprocess.call([python, "-m", "venv", "--clear", folder]):
            print("STOP: the private Python could not be made. On Ubuntu or Debian, install python3-venv first. Then run this again.")
            return 2
        open(os.path.join(folder, MINE), "w").close()  # only a folder with this mark is ever emptied
    print("2 of 3. Adding the parts that the tool needs")
    if subprocess.call([mine, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", os.path.join(os.path.dirname(HERE), "requirements.txt")]):
        print("STOP: a part could not be downloaded. Check the internet connection. Then run this again.")
        return 2
    print("3 of 3. Checking each form against its official source\n", flush=True)
    if subprocess.call([mine, os.path.join(HERE, "forms.py"), "check"]) not in (0, 1):
        return 2
    print("\nREADY. The tool is set up." + ("" if shutil.which("soffice") or os.path.exists("/Applications/LibreOffice.app") else
          " LibreOffice is not on this computer. The tool works without it, but it cannot test the Excel totals a second time."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
