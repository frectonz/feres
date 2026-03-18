#!/usr/bin/env python3
"""Fetch Feres ride-hailing emails from Gmail via IMAP."""

import imaplib
import email
import os
import getpass
import json
from email.header import decode_header
from datetime import datetime


IMAP_SERVER = "imap.gmail.com"
IMAP_PORT = 993
EMAILS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "emails")


def decode_subject(msg):
    subject = msg.get("Subject", "")
    decoded_parts = decode_header(subject)
    parts = []
    for part, charset in decoded_parts:
        if isinstance(part, bytes):
            parts.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(part)
    return " ".join(parts)


def get_email_body(msg):
    """Extract text and HTML body from email message."""
    text_body = ""
    html_body = ""

    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            try:
                payload = part.get_payload(decode=True)
                if payload is None:
                    continue
                charset = part.get_content_charset() or "utf-8"
                decoded = payload.decode(charset, errors="replace")

                if content_type == "text/plain":
                    text_body += decoded
                elif content_type == "text/html":
                    html_body += decoded
            except Exception:
                continue
    else:
        content_type = msg.get_content_type()
        try:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                decoded = payload.decode(charset, errors="replace")
                if content_type == "text/plain":
                    text_body = decoded
                elif content_type == "text/html":
                    html_body = decoded
        except Exception:
            pass

    return text_body, html_body


def main():
    print("=== Feres Email Fetcher ===\n")

    # Accept credentials via env vars or interactive input
    username = os.environ.get("GMAIL_USER") or input("Gmail address: ").strip()
    password = os.environ.get("GMAIL_APP_PASSWORD") or getpass.getpass("App password (16 chars, no spaces): ").strip()

    print(f"\nConnecting to {IMAP_SERVER}...")
    mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)

    try:
        mail.login(username, password)
        print("Logged in successfully.")
    except imaplib.IMAP4.error as e:
        print(f"Login failed: {e}")
        print("Make sure you're using an App Password, not your regular password.")
        print("Get one at: https://myaccount.google.com/apppasswords")
        return

    mail.select('"[Gmail]/All Mail"')

    # Search for emails from Feres
    # Try multiple search criteria to catch all Feres emails
    search_queries = [
        '(FROM "feres")',
        '(SUBJECT "feres")',
        '(BODY "feres")',
    ]

    all_ids = set()
    for query in search_queries:
        try:
            status, data = mail.search(None, query)
            if status == "OK" and data[0]:
                ids = data[0].split()
                all_ids.update(ids)
                print(f"  Search '{query}': found {len(ids)} emails")
        except Exception as e:
            print(f"  Search '{query}' failed: {e}")

    if not all_ids:
        print("\nNo Feres emails found. Try checking your Gmail for the sender address.")
        mail.logout()
        return

    print(f"\nTotal unique emails found: {len(all_ids)}")

    os.makedirs(EMAILS_DIR, exist_ok=True)

    emails_data = []

    for i, email_id in enumerate(sorted(all_ids, key=lambda x: int(x)), 1):
        status, msg_data = mail.fetch(email_id, "(RFC822)")
        if status != "OK":
            continue

        raw_email = msg_data[0][1]
        msg = email.message_from_bytes(raw_email)

        subject = decode_subject(msg)
        sender = msg.get("From", "")
        date_str = msg.get("Date", "")
        text_body, html_body = get_email_body(msg)

        # Save raw .eml file
        eml_path = os.path.join(EMAILS_DIR, f"{i:04d}.eml")
        with open(eml_path, "wb") as f:
            f.write(raw_email)

        # Save parsed data
        email_entry = {
            "id": i,
            "subject": subject,
            "from": sender,
            "date": date_str,
            "text_body": text_body,
            "html_body": html_body,
        }
        emails_data.append(email_entry)

        print(f"  [{i}/{len(all_ids)}] {date_str[:20]:20s} | {subject[:60]}")

    # Save all parsed emails as JSON for inspection
    json_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw_emails.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(emails_data, f, ensure_ascii=False, indent=2)

    print(f"\nDone! Saved {len(emails_data)} emails.")
    print(f"  Raw .eml files: {EMAILS_DIR}/")
    print(f"  Parsed JSON:    {json_path}")
    print("\nNext step: run the parser to extract ride data.")

    mail.logout()


if __name__ == "__main__":
    main()
