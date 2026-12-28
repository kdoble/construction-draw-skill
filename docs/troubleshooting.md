# Setup and troubleshooting

Use a terminal in the extracted repository. Substitute `py` on Windows. `python3 start.py` offers setup and the demo. `python3 start.py --check` only checks the software. Exit 0 means all software checks passed. Exit 1 means a missing component and exit 2 means the command failed. Public form verification is separate.

| Symptom | Action |
|---|---|
| Python missing | Install Python 3.10 or later. Reopen the terminal and run `python3 --version`. |
| Missing modules or pip failed | Run `python3 start.py --install`. Allow the dependency and form checks. Ubuntu may need python3-venv. For isolation, set CONSTRUCTION_DRAW_HOME to a new private folder. |
| Excel verification unavailable | Install LibreOffice Calc, then rerun the check. Use the standard Program Files location on Windows or the Applications folder on Mac. Check the PDF print area before sending. |
| No scan suggestions | Install Tesseract with English. Confirm eng appears in `tesseract --list-langs`. Use the [review workflow](../skills/construction-draw/references/discovery.md#confirm-scans) for scanned PDFs. |
| Form hold | Run `python3 skills/construction-draw/scripts/forms.py status` in the installed Python. Retry the affected form with `forms.py check FORM_ID`. Keep the hold until the required source has been verified. |
| Demo failed | Use an existing writable parent outside Git with `python3 start.py --demo --output PATH`. Use a clean checkout if fictional assets changed. |
| Source incomplete | Test [cloud access](connections.md) using a dedicated fictional scope. For private inputs check the label, folder, pagination limits and local availability. Narrow the search and rerun. |
| Wrong draw or duplicate | Compare the originals with the register. Resolve conflicting assignments and rerun discovery. A file name alone cannot verify payment. |
| Approval code rejected | Use an interactive terminal. Start a fresh review, open the newly generated preview and check the last page. Do not reuse earlier decisions. |

A completed demo writes to a new temporary folder unless you select an output parent. Copy anything you want to retain to private storage. For bug reports use only fictional data and sanitized steps.
