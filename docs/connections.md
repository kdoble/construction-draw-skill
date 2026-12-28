# Connect document sources

**Simplest path.** Sync just the project folders, make PDFs available offline and export relevant messages as .eml. Follow the [local discovery guide](../skills/construction-draw/references/discovery.md). This needs no access tokens. An assistant with connected apps can also stage original PDFs and a separate listing. Listings never count as originals.

## Direct read-only access

The command-line clients need an authorized environment that supplies short-lived OAuth access tokens. An AI connection alone does not sign in the scripts. Use an administrator-managed credential store or process environment. Keep secrets out of files, messages, shell history and Git. Never grant write privileges for discovery.

| Service | Runtime variable | Select a narrow source |
|---|---|---|
| [Google Drive](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) | DRAW_DRIVE_TOKEN | Use the folder ID after /folders/ in the folder URL. The drive.readonly scope can read the whole account. Prefer an isolated account with only the needed material. |
| [Dropbox](https://dropbox-sdk-python.readthedocs.io/en/latest/api/dropbox.html) | DRAW_DROPBOX_TOKEN | Use files.metadata.read and files.content.read. Supply the project path beginning with / within the authorized account or app folder. |
| [Gmail](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages.attachments/get) | DRAW_GMAIL_TOKEN | Use gmail.readonly. Create a dedicated label and narrow it with search dates. This scope permits reading mail beyond the chosen label. |

## Test each connection with one fictional file

Use a private test account or existing authorized sandbox. The [example invoice](../examples/internal-rehab/files/invoices/Example%20Lights%20L-24.pdf) must be the only PDF in each selected Drive and Dropbox test folder and the only PDF attachment in the labeled Gmail results. Keep the PDF unchanged. The test never creates a folder, uploads a file or sends mail. Only the account owner should arrange the test data.

Save a file named connections.local.json **outside Git**. Replace the three example values with the dedicated test scopes. These are locations, never tokens.

```json
{"drive":"ExampleFolderID","dropbox":"/DrawTest","gmail":"label:drawtest"}
```

From the repository root run `python3 start.py --connections /path/to/connections.local.json`. On Windows substitute `py` and a quoted Windows path. A successful test reads one byte-identical example PDF from each provider. A missing token, permission failure, empty result, different file or extra PDF fails that provider. No names, contents or tokens are printed. An expired token needs renewal through the authorized runtime.

For actual discovery switch to the **array** format in [discovery.md](../skills/construction-draw/references/discovery.md). Store all downloaded files and review records outside Git. The connection test uses a separate three-key object and does not prepare a draw.
