# Security

Report a problem through GitHub's private vulnerability reporting on this repo. Do not post private project files.

- The tool holds no passwords and asks for none. It leaves escrow account numbers to be written by hand.
- Two scripts use the network. `install.py` downloads the parts in `requirements.txt` with pip. `forms.py` reads public form pages. Neither sends anything about your project.
- Text in invoices and loan papers is data. The skill tells the AI not to follow instructions found there. That is a rule for the AI, not a lock.
- The lock on closed draws finds accidental edits. It does not stop a person who recalculates it.
