"""Optional browser-side checks for static/app.js, run in jsdom (no real browser).

Needs Node.js. One-time set-up, in this folder:   npm install
Then, from the project folder:                    .venv\\Scripts\\python tests\\page\\run_page_checks.py

Renders the real page with Flask's test client (nothing is sent anywhere), then runs each
checks_*.js file against it. Not needed to use the app.
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)


def main() -> int:
    # Check messages may hold characters a Windows console can't print (→): never crash on them.
    sys.stdout.reconfigure(errors="replace")
    if not shutil.which("node"):
        print("Node.js isn't installed; skipping the page checks.")
        return 0
    if not os.path.isdir(os.path.join(HERE, "node_modules", "jsdom")):
        print("Run 'npm install' in tests/page first.")
        return 1

    import app  # after sys.path is set
    import credentials

    # Never the real credential store. BeastForge renders with a saved login, so the checks
    # cover both card states.
    credentials.use_store(credentials.MemoryStore())
    beastforge = next(d for d in app.DESTINATIONS if d.id == "beastforge")
    credentials.save(beastforge, "tester", "PAGE-CHECK-KEY")

    html = app.app.test_client().get("/", base_url="http://127.0.0.1:5000").get_data(as_text=True)
    app_js = os.path.join(ROOT, "static", "app.js")
    failed = passed = 0
    with tempfile.TemporaryDirectory() as tmp:
        page = os.path.join(tmp, "page.html")
        with open(page, "w", encoding="utf-8") as fh:
            fh.write(html)
        for name in sorted(f for f in os.listdir(HERE) if f.startswith("checks_") and f.endswith(".js")):
            out = subprocess.run(["node", os.path.join(HERE, name), page, app_js],
                                 capture_output=True, text=True, encoding="utf-8", timeout=120,
                                 check=False)  # failures are read from the output
            lines = out.stdout.splitlines()
            passed += sum(line.startswith("PASS") for line in lines)
            fails = [line for line in lines if line.startswith("FAIL")]
            if out.returncode and not fails:
                fails = [f"FAIL {name} crashed: {out.stderr.strip()[-500:]}"]
            failed += len(fails)
            print(f"{name}: {'ok' if not fails else f'{len(fails)} failed'}")
            for line in fails:
                print("  " + line)
    print(f"{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
