"""Read-only PDF sources. Never follow redirects, open links or use remote filenames as paths."""
import base64
from email import policy
from email.parser import BytesParser
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
from urllib.parse import quote, urlencode

LIMIT = 25 * 1024 * 1024
HOSTS = {"drive": "www.googleapis.com", "gmail": "gmail.googleapis.com",
         "dropbox": "api.dropboxapi.com", "download": "content.dropboxapi.com"}


def request(service, path, *, params=None, body=None, binary=False):
    provider = "dropbox" if service == "download" else service
    token = os.environ["DRAW_" + provider.upper() + "_TOKEN"]
    headers = {"Authorization": "Bearer " + token}
    payload = None
    if service == "download":
        headers["Dropbox-API-Arg"] = json.dumps(body)
    elif body is not None:
        payload = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if params:
        path += "?" + urlencode(params)
    conn = HTTPSConnection(HOSTS[service], timeout=30)
    try:
        conn.request("POST" if body is not None else "GET", path, payload, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Source unavailable")
        size = LIMIT if binary else LIMIT * 2
        data = response.read(size + 1)
        if len(data) > size:
            raise ValueError("Response too large")
        return data if binary else json.loads(data)
    finally:
        conn.close()


def pages(provider, path, **params):
    for _ in range(50):
        result = request(provider, path, params=params)
        if result.get("incompleteSearch"):
            raise ValueError("Incomplete search")
        yield result
        if not result.get("nextPageToken"):
            return
        params["pageToken"] = result["nextPageToken"]
    raise ValueError("Page limit")


def segment(value):
    if not re.fullmatch(r"[\w=-]+", value, re.ASCII):
        raise ValueError("Invalid ID")
    return quote(value, safe="")


def drive(folder):
    path = "/drive/v3/files"
    pending = [(segment(folder), "")]
    seen = set()
    while pending:
        parent, prefix = pending.pop()
        if parent in seen or len(seen) >= 100:
            raise ValueError("Folder limit")
        seen.add(parent)
        for page in pages("drive", path, q=f"'{parent}' in parents and trashed = false",
                          fields="nextPageToken,incompleteSearch,files(id,name,mimeType)",
                          supportsAllDrives="true", includeItemsFromAllDrives="true"):
            for item in page["files"]:
                ident = segment(item["id"])
                if item["mimeType"] == "application/vnd.google-apps.folder":
                    pending.append((ident, prefix+item["name"]+"/"))
                elif item["mimeType"] == "application/pdf":
                    yield prefix+item["name"], ident, request("drive", path+"/"+ident, binary=True,
                                                      params={"alt":"media","supportsAllDrives":"true"})


def dropbox(folder):
    if not folder.startswith("/") or not folder.strip("/") or ".." in folder.split("/"):
        raise ValueError("Select a project folder")
    path = "/2/files/list_folder"
    result = request("dropbox", path, body={"path":folder, "recursive":True})
    for _ in range(50):
        for item in result["entries"]:
            if item[".tag"] == "file" and item["name"].lower().endswith(".pdf"):
                yield item.get("path_display", item["name"]), item["id"], request("download", "/2/files/download",
                                                       body={"path":item["id"]}, binary=True)
        if not result["has_more"]:
            return
        result = request("dropbox", path+"/continue", body={"cursor":result["cursor"]})
    raise ValueError("Page limit")


def parts(part):
    if part.get("filename","").lower().endswith(".pdf") or part.get("mimeType") == "application/pdf":
        yield part
    for child in part.get("parts", []):
        yield from parts(child)


def gmail(query):
    path = "/gmail/v1/users/me/messages"
    count = 0
    for page in pages("gmail", path, q=query+" has:attachment filename:pdf"):
        for msg in page.get("messages", []):
            count += 1
            if count > 250:
                raise ValueError("Narrow email search")
            ident = segment(msg["id"])
            url = path+"/"+ident
            message = request("gmail", url, params={"format":"full"})
            for i, part in enumerate(parts(message["payload"])):
                body = part["body"]
                if body.get("attachmentId"):
                    body = request("gmail", url+"/attachments/"+segment(body["attachmentId"]))
                yield part.get("filename") or "attachment.pdf", f"{ident}/{i}", base64.b64decode(
                    body["data"]+"==", altchars=b"-_", validate=False)


def local(folder):
    root = Path(folder)
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Missing folder")
    root = root.resolve()
    if root == root.parent:
        raise ValueError("Select a project folder")
    def fail(error):
        raise error
    for parent, dirs, files in os.walk(root, onerror=fail):
        for name in dirs + files:
            path = Path(parent)/name
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError("Linked path")
        for name in files:
            path = Path(parent)/name
            if path.suffix.lower() not in (".pdf", ".eml"):
                continue
            if not path.is_file() or path.stat().st_size > LIMIT:
                raise ValueError("Invalid file")
            data = path.read_bytes()
            ref = path.relative_to(root).as_posix()
            if name.lower().endswith(".pdf"):
                yield root.name+"/"+ref, ref, data
            else:
                message = BytesParser(policy=policy.default).parsebytes(data)
                for i, part in enumerate(message.walk()):
                    filename = part.get_filename() or ""
                    if part.get_content_type() == "application/pdf" or filename.lower().endswith(".pdf"):
                        yield root.name+"/"+ref+"/"+(filename or "attachment.pdf"), f"{ref}/{i}", part.get_payload(decode=True)

                    if part.defects:
                        yield name, ref, b""


def listing(filename):
    """Connector metadata is a lead only, never proof."""
    path = Path(filename)
    if not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("Invalid listing")
    for item in json.loads(path.read_text(encoding="utf-8")):
        name, ref = item["name"], item["reference"]
        if not isinstance(name, str) or not isinstance(ref, str) or not name or not ref:
            raise ValueError("Invalid listing row")
        yield name, ref, None


READERS = {"listing":listing, "drive":drive, "dropbox":dropbox, "gmail":gmail, "local":local}
