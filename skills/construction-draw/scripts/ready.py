"""Make sure that the right Python and its parts are here before anything else loads.

Written so that an old Python can read it. The other scripts import it first.
"""
import importlib.util
import os
import subprocess
import sys

NEEDS = ("openpyxl", "reportlab", "pypdf", "pypdfium2", "PIL")
HERE = os.path.dirname(os.path.abspath(__file__))


def home():
    return os.environ.get("CONSTRUCTION_DRAW_HOME") or os.path.join(os.path.expanduser("~"), ".construction-draw")


def own_python():
    """The private Python that install.py makes."""
    folder = os.path.join(home(), "python")
    return os.path.join(folder, "Scripts", "python.exe") if os.name == "nt" else os.path.join(folder, "bin", "python3")


def missing():
    if sys.version_info < (3, 10):
        return "Python 3.10 or later (this one is %d.%d)" % sys.version_info[:2]
    return ", ".join(n for n in NEEDS if importlib.util.find_spec(n) is None)


def go():
    lack, mine = missing(), own_python()
    script = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    inside = os.path.realpath(sys.prefix) == os.path.realpath(os.path.join(home(), "python"))
    if not lack and (inside or not os.path.exists(mine) or os.path.dirname(script) != HERE):
        return
    # The private Python has the versions that were tested, so it goes first
    if os.path.exists(mine) and os.path.dirname(script) == HERE and not os.environ.get("CONSTRUCTION_DRAW_READY"):
        sys.exit(subprocess.call([mine, script] + sys.argv[1:], env=dict(os.environ, CONSTRUCTION_DRAW_READY="1")))
    if not lack:
        return
    sys.stderr.write('SETUP NEEDED: missing %s.\nRun this once, then try again:\n  python3 "%s"\n' % (lack, os.path.join(HERE, "install.py")))
    sys.exit(2)


go()
