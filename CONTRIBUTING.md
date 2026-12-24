# Contributing

- Use made-up data only. Never post a real invoice, waiver or address.
- Each new rule needs a test with a bad case that fails without the rule.
- Never reword official waiver text. Change `waivers/source` with its address and date, then run `python3 tools/make_waiver_forms.py`.
- After a form changes, read it first. Then run `python3 tools/make_register.py`. That command trusts what the agency posts today.
- To rebuild the examples, move `examples` away and run `python3 tools/make_examples.py`.
- Run `python3 tests/run_all.py`.
