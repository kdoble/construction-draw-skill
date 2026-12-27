"""Offline stand-in for the form version check. Tests never go to the network."""
import json, os, sys
from datetime import date
from pathlib import Path
ROOT = Path(__file__).parents[1]
SCRIPTS = ROOT / "skills/construction-draw/scripts"
FIX = ROOT / "tests/fixtures"
sys.path.insert(0, str(SCRIPTS))
import forms

def home(path, **over):
    """A folder where every form was checked today. over: form id with - and . as _ -> status changes."""
    import hashlib
    path = Path(path); (path / "forms").mkdir(parents=True, exist_ok=True)
    raw = (FIX / "hud_9250_blank.pdf").read_bytes()
    (path / "forms/HUD-9250.pdf").write_bytes(raw)
    s = {i: {"result": "CURRENT", "why": "test", "checked": str(date.today()), "source_sha": hashlib.sha256(raw).hexdigest(), "ours": forms.ours(f)} for i, f in forms.registry().items()}
    for i in s:
        s[i].update(over.get(i.replace("-", "_").replace(".", "_"), {}))
    (path / "forms_status.json").write_text(json.dumps(s)); os.environ["CONSTRUCTION_DRAW_HOME"] = str(path)
    return path
