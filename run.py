#!/usr/bin/env python3
"""Fetch, parse, and visualize Feres ride history in one step."""

import subprocess
import sys
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def run(script):
    path = os.path.join(SCRIPT_DIR, script)
    print(f"\n{'=' * 50}")
    print(f"  Running {script}")
    print(f"{'=' * 50}\n")
    result = subprocess.run([sys.executable, path])
    if result.returncode != 0:
        print(f"\n{script} failed. Stopping.")
        sys.exit(1)


def main():
    print("=== Feres Ride History Pipeline ===")

    # Check for credentials
    if not os.environ.get("GMAIL_USER") or not os.environ.get("GMAIL_APP_PASSWORD"):
        print("\nSet your Gmail credentials as environment variables:")
        print('  GMAIL_USER="you@gmail.com" GMAIL_APP_PASSWORD="xxxx" python3 run.py')
        print("\nGet an App Password at: https://myaccount.google.com/apppasswords")
        sys.exit(1)

    run("fetch.py")
    run("parse.py")
    run("visualize.py")

    dashboard_path = os.path.join(SCRIPT_DIR, "dashboard.html")
    print(f"\n{'=' * 50}")
    print(f"  Done! Open your dashboard:")
    print(f"  file://{dashboard_path}")
    print(f"{'=' * 50}")


if __name__ == "__main__":
    main()
