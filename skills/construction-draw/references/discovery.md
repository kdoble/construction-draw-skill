# Find supporting PDFs

For an internal reimbursement, start with the [registers and controls](internal-rehab.md). Keep the project, search configuration and downloads outside Git. Use a private folder with restricted access. Synced folders may upload copies. Discovery retains the fetched PDFs, including unmatched ones, and a private inventory for review. Use a separate, narrow source folder per project or draw.

## Choose the sources

Save a UTF-8 JSON array as sources.local.json outside the repository. Use only the entries you need. Example with fictional scopes:

```json
[
  {"drive":"EXAMPLE_FOLDER_ID"},
  {"dropbox":"/Juniper Court/Draw 2"},
  {"gmail":"label:juniper after:2025/02/01 before:2025/04/01"},
  {"local":"private-inbox"}
]
```

Local mode needs no cloud credentials. Point it to a synced Google Drive or Dropbox folder, saved email (.eml) files or exported PDFs. Relative paths start at the working directory. Keep the project outside the input tree. Use forward slashes on Windows.

For direct API access, an authorized runtime must already supply short-lived bearer tokens in DRAW_DRIVE_TOKEN, DRAW_DROPBOX_TOKEN or DRAW_GMAIL_TOKEN for the selected providers. Use read-only Drive and Gmail scopes and Dropbox files.metadata.read and files.content.read. No interactive sign-in or token refresh. Never paste credentials into the project, chat or source files. A connected AI account does not automatically supply shell tokens.

For connected assistants, list each selected folder recursively and paginate email search results. Request original attachments through authorized tools. Store the originals in an isolated input folder and use local mode. If only metadata is available, save a JSON array such as `[{"name":"Check 201.pdf","reference":"example-file-id"}]` and add `{"listing":"private-list.json"}` to the source array. Use stable identifiers, never temporary URLs. A listing is a lead only. Gmail searches add has:attachment and filename:pdf. Other mail providers can use .eml exports. Links, archives, pictures, cloud-native documents and email body text are not proof PDFs.

## Run and review

```sh
python3 skills/construction-draw/scripts/draw.py discover PROJECT 2 sources.local.json
```

The command builds the same workbook, request, combined PDF and unsent approval draft as rehab. It prints the path to discovery-*/inventory.json, including original names, source references, hashes, candidates, scan flags and listing leads. Open the original for each disputed entry. Verify property, issuer, dates, signature, totals, cleared status and every page before approving. Scans need visual review. Search only the correct property because the matcher cannot authenticate documents or prove ownership.

Identical copies count once. Different matching versions, conflicting draw labels, missing pinned files, missing evidence and source failures require review. A filename cannot authorize attachment. Exit 0 means the automated checks cleared, 1 means review the draft and 2 means preparation failed. Rerun discovery after correcting inputs. The ordinary rehab command does not reuse a previous search.

Limits per run include 500 documents, 500 MiB of PDFs, 25 MiB per PDF or local message, 40 pages per PDF, 250 messages per Gmail query and 100 folders per Drive source. Narrow the scope and rerun if a source is incomplete. No uploads, message sends or payments.

Provider references: [Drive](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/list), [Dropbox](https://www.dropbox.com/developers/documentation/http/documentation#files-list_folder), [Gmail](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages.attachments/get).
