# Contributing

- Use made-up data only. Never post a real invoice, waiver or address.
- Each new rule needs a bad case in `tests/test_rules.py`. The suite fails if a rule has none.
- Never reword official waiver text. Change `waivers/source` with its address and date, then run `python3 tools/make_waiver_forms.py`.
- The tests need the parts in `requirements.txt`. For your own work, use `pip install -r requirements.txt` in a venv.
- After a form changes, read it first. Then run `python3 tools/make_register.py`. That command trusts what the agency posts today.
- To rebuild the examples, run `python3 tools/make_examples.py NEW_FOLDER`, then compare it with `examples`.
- Run `python3 tests/run_all.py`.
