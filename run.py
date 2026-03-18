#!/usr/bin/env python3
"""Fetch, parse, and visualize Feres ride history in one step."""

import subprocess
import sys
import os
import getpass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def run(script, env=None):
    path = os.path.join(SCRIPT_DIR, script)
    print(f"\n{'=' * 50}")
    print(f"  Running {script}")
    print(f"{'=' * 50}\n")
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    result = subprocess.run([sys.executable, path], env=run_env)
    if result.returncode != 0:
        print(f"\n{script} failed. Stopping.")
        sys.exit(1)


def main():
    print("=== Feres Ride History Pipeline ===\n")

    print("First, you'll need a Gmail App Password.")
    print("Go to: https://myaccount.google.com/apppasswords")
    print("(You may need to enable 2-Step Verification first)")
    print('Create an App Password for "Mail" and copy the 16-character code.\n')

    username = input("Gmail address: ").strip()
    password = getpass.getpass("App Password: ").strip()

    if not username or not password:
        print("Both fields are required.")
        sys.exit(1)

    env = {"GMAIL_USER": username, "GMAIL_APP_PASSWORD": password}

    run("fetch.py", env=env)
    run("parse.py")
    run("visualize.py")

    dashboard_path = os.path.join(SCRIPT_DIR, "dashboard.html")
    print(f"\n{'=' * 50}")
    print(f"  Done! Open your dashboard:")
    print(f"  file://{dashboard_path}")
    print(f"{'=' * 50}")


if __name__ == "__main__":
    main()
