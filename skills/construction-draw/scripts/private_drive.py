"""Optional owner-only Google Drive delivery. No sharing or permission changes."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from draw import Job
from engine import DrawError
from evidence import sha

FIELDS = "id,webViewLink,ownedByMe,shared,permissions(type,role),sha256Checksum,parents,trashed"
FOLDER = "application/vnd.google-apps.folder"


def private_file(api, file_id):
    item = api.get(fileId=file_id, fields=FIELDS).execute(num_retries=0)
    permissions = item.get("permissions") or []
    if (item.get("ownedByMe") is not True or item.get("shared") is not False or
            item.get("trashed") is not False or len(permissions) != 1 or
            permissions[0].get("type") != "user" or permissions[0].get("role") != "owner"):
        raise DrawError("Drive could not verify owner-only access. Stop and inspect the destination.")
    return item


def verify_local(job, root):
    if not job.ok:
        raise DrawError("Draft cannot be uploaded")
    job.was_built()
    if root.is_symlink() or root.resolve().parent != job.dir.resolve() or not root.name.startswith("delivery_"):
        raise DrawError("Select a delivery directory from this draw")
    folder = root / "Lender"
    info = json.loads((root / "files.json").read_text(encoding="utf-8"))
    slug = f"draw_{job.n:02d}"
    expected = {slug + "_package.pdf", slug + ".xlsx"}
    expected.update(n for n in job.lender_filled if n.lower().endswith(".xlsx"))
    if (info.get("build") != sha(job.dir / "out/.build.json") or folder.is_symlink()
            or set(info["files"]) != expected or {p.name for p in folder.iterdir()} != expected):
        raise DrawError("Stale delivery or unexpected files. Prepare a new delivery.")
    for p in folder.iterdir():
        if p.is_symlink() or not p.is_file() or sha(p) != info["files"][p.name]:
            raise DrawError("A delivery file changed. Review a new delivery before upload.")
    return info["files"]


def upload(job, root, api, media):
    files = verify_local(job, root)
    receipt = root / "drive-receipt.json"
    if receipt.exists():
        raise DrawError("This delivery already has a Drive attempt. Inspect the receipt before preparing another.")
    # Exclusive creation prevents duplicate submissions. No automatic retries or remote cleanup.
    with receipt.open("x", encoding="utf-8") as f:
        result = api.create(body={"name": "Draw " + str(job.n) + " " + root.name, "mimeType": FOLDER,
                                  "parents": ["root"]}, fields="id").execute(num_retries=0)
        folder_id = result["id"]
        json.dump({"id": folder_id, "complete": False}, f)
    private_file(api, folder_id)
    uploaded = {}
    for name, digest in files.items():
        path = root / "Lender" / name
        if path.is_symlink() or sha(path) != digest:
            raise DrawError("Delivery changed during upload")
        private_file(api, folder_id)
        item = api.create(body={"name": name, "parents": [folder_id]}, media_body=media(str(path)),
                          fields="id").execute(num_retries=0)
        back = private_file(api, item["id"])
        if back.get("sha256Checksum") != digest or back.get("parents") != [folder_id]:
            raise DrawError("Drive file verification failed. Inspect the incomplete folder.")
        uploaded[name] = item["id"]
    link = private_file(api, folder_id).get("webViewLink", "")
    if urlparse(link).netloc != "drive.google.com" or urlparse(link).scheme != "https":
        raise DrawError("Missing verified Drive folder URL")
    receipt.write_text(json.dumps({"id": folder_id, "files": uploaded, "url": link, "complete": True}, indent=2),
                       encoding="utf-8")
    return link


def main(args):
    if len(args) != 4 or args[0] != "--upload-owner-only":
        raise DrawError("Usage: private_drive.py --upload-owner-only PROJECT N DELIVERY_FOLDER")
    job = Job(args[1], args[2])
    root = Path(args[3])
    verify_local(job, root)
    try:
        import google.auth
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        raise DrawError("Optional Google Drive client missing. See references/delivery.md. Local delivery is ready.")
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.file"])
    api = build("drive", "v3", credentials=credentials, cache_discovery=False).files()
    print("Owner only. No lender access granted.", upload(job, root, api, MediaFileUpload))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except DrawError as exc:
        sys.exit(f"STOP: {exc}")
    except Exception as exc:
        sys.exit(f"STOP: {type(exc).__name__}. Check Drive and the delivery receipt before retrying. No access granted by this script.")
