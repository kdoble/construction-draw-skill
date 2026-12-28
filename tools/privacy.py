"""Inspect staged bytes, including new files. Never echo matching content."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "tools/reviewed-assets.json"
SENSITIVE = re.compile(
    r"(?i)(?:^|/)(?:\.env(?:\..*)?|\.ssh|credentials(?:\..*)?|secrets?|private|projects?|"
    r"sources\.local\.json|funding\.json|inventory\.json|discovery-[^/]*|(?:\.incomplete-)?review-\d+[^/]*|"
    r"delivery_[^/]*|out(?:_previous|_archive_.*)?|[^/]*\.(?:pem|key|eml|msg|p12|sqlite|log))(?:/|$)")
RULES = {
    "key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    "credential": r"\b(?:gh[pousr]_[\w]{25,}|github_pat_[\w]{25,}|AKIA[A-Z0-9]{16}|ya29\.[\w-]{15,}|sk-[\w-]{25,})",
    "secret assignment": r"""(?i)\b(?:password|api[_-]?key|client_secret|access_token|refresh_token|DRAW_\w+_TOKEN)["']?\s*[:=]\s*["']?[a-z0-9_./+=-]{12,}""",
    "signed link": r"(?i)(?:x-amz-signature|x-goog-signature|access_token)=[^&\s]{8,}|dropbox\.com/scl/fi/",
    "personal identifier": r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)",
    "bank details": r"(?i)\b(?:routing|account|aba)(?:\s+(?:number|no\.?))?\s*[:#]?\s*\d{7,}",
    "personal folder": r"(?:/Use" r"rs/|[A-Za-z]:[\\/]+Users[\\/]+)[^/\\\s]+[/\\]",
    "email address": r"(?i)[\w.+-]+@(?!example\.(?:org|net|com)\b|[\w.-]+\.example\b)[\w.-]+\.[a-z]{2,}",
}


def git(*args, data=None):
    return subprocess.run(["git", "-C", str(ROOT), *args], input=data, capture_output=True, check=True).stdout


def check(name, data, assets, markers=()):
    if SENSITIVE.search(name):
        return "private path"
    if any(m.casefold().encode() in name.lower().encode()+b"\n"+data.lower() for m in markers):
        return "private marker"
    if name in assets:
        return None if hashlib.sha256(data).hexdigest() == assets[name] else "asset changed"
    if (name.startswith(("examples/","tests/fixtures/")) and not name.endswith(".md")) or not (
            name.endswith((".py",".md",".yml",".yaml")) or
            name in (MANIFEST,"LICENSE",".gitignore",".gitattributes","requirements.txt",
                     "skills/construction-draw/requirements.txt",".claude-plugin/plugin.json",
                     ".claude-plugin/marketplace.json")):
        return "unreviewed file"
    if b"\0" in data or data.startswith((b"%PDF",b"PK\x03\x04")):
        return "binary disguised as text"
    content = name+"\n"+data.decode("utf-8")
    for kind, pattern in RULES.items():
        if re.search(pattern,content):
            return kind
    return None


def staged():
    records = git("ls-files","--stage","-z").rstrip(b"\0").split(b"\0")
    entries = []
    for record in records:
        info, name = record.split(b"\t",1)
        mode, oid, stage = info.split()
        if mode not in (b"100644",b"100755") or stage != b"0":
            raise ValueError("Unresolved or linked file")
        entries.append((name.decode(),oid))
    from io import BytesIO
    stream = BytesIO(git("cat-file","--batch",data=b"".join(oid+b"\n" for _,oid in entries)))
    files = {}
    for name, oid in entries:
        found, kind, size = stream.readline().split()
        if found != oid or kind != b"blob":
            raise ValueError("Invalid object")
        data = stream.read(int(size))
        if len(data)!=int(size) or stream.read(1)!=b"\n":
            raise ValueError("Incomplete object")
        files[name] = data
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markers",type=Path,help="UTF-8 file outside Git, one private term per line")
    args = parser.parse_args()
    markers = []
    if args.markers:
        if args.markers.resolve().is_relative_to(ROOT):
            raise ValueError("Marker file must be outside the repository")
        markers = [x.strip() for x in args.markers.read_text(encoding="utf-8").splitlines() if x.strip()]
        if not markers:
            raise ValueError("Empty marker file")
    files = staged()
    assets = json.loads(files[MANIFEST])
    if not assets or set(assets)-files.keys() or any(
            n.endswith((".py",".md",".yml",".yaml")) or n == MANIFEST for n in assets):
        raise ValueError("Review the asset manifest")
    failures = 0
    for i,(name,data) in enumerate(sorted(files.items()),1):
        reason = check(name,data,assets,markers)
        if reason:
            failures += 1
            print("Blocked index entry",i,reason)
    print(len(files),"index files inspected.",failures,"blocked.")
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print("Privacy check incomplete.",type(error).__name__, file=sys.stderr)
        sys.exit(2)
