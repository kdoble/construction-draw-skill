"""Run every test, several at a time. Exit code 0 only if all pass."""
import os, re, subprocess, sys, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

def ids(s):
    for t in s:
        if isinstance(t, unittest.TestSuite): yield from ids(t)
        else: yield t.id()

def run(names):
    r = subprocess.run([sys.executable, "-m", "unittest", *names], cwd=HERE, capture_output=True, text=True)
    return names, r.returncode, r.stderr

if __name__ == "__main__":
    found = list(ids(unittest.defaultTestLoader.discover(str(HERE))))
    slow = [i for i in found if i.startswith("test_package")]
    jobs = [[i] for i in slow] + [[i for i in found if i not in slow]]
    with ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as pool:
        results = list(pool.map(run, jobs))
    bad = [(n, e) for n, c, e in results if c]
    skipped = sum(int(s) for _, _, e in results for s in re.findall(r"skipped=(\d+)", e))
    ran = sum(int(s) for _, _, e in results for s in re.findall(r"^Ran (\d+) test", e, re.M))
    for n, e in bad: print(e)
    print(f"{ran} tests, {len(bad)} failed groups, {skipped} skipped")
    sys.exit(1 if bad or ran != len(found) or (skipped and os.getenv("DRAW_REQUIRE_FULL_TESTS")) or len(found) < 90 else 0)
