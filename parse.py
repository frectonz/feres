#!/usr/bin/env python3
"""Parse Feres ride receipt emails and extract structured ride data."""

import json
import re
import os
from html.parser import HTMLParser


class TextExtractor(HTMLParser):
    """Extract visible text from HTML, preserving structure."""

    def __init__(self):
        super().__init__()
        self.texts = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = False
        if tag in ("p", "div", "tr", "br", "span"):
            self.texts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.texts.append(data)

    def get_text(self):
        return "".join(self.texts)


def extract_text(html):
    parser = TextExtractor()
    parser.feed(html)
    return parser.get_text()


def parse_ride(html):
    """Parse a single Feres ride receipt HTML into structured data."""
    text = extract_text(html)
    # Clean up into non-empty trimmed lines
    lines = [l.strip() for l in text.split("\n")]
    lines = [l for l in lines if l]

    ride = {}

    def find_line(keyword):
        """Find the index of a line containing the keyword."""
        for i, l in enumerate(lines):
            if keyword in l:
                return i
        return -1

    def line_after(keyword):
        """Get the line after the one containing the keyword."""
        idx = find_line(keyword)
        if idx >= 0 and idx + 1 < len(lines):
            return lines[idx + 1]
        return None

    # Date - "27 Mar 2025"
    for line in lines:
        m = re.match(r"^(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4})$", line)
        if m:
            ride["date"] = m.group(1)
            break

    # Duration and distance - on separate lines: "50.95" "min" "/ 19.6" "km"
    for i, line in enumerate(lines):
        if line == "min" and i > 0 and i + 2 < len(lines):
            try:
                duration = float(lines[i - 1])
                dist_line = lines[i + 1]  # "/ 19.6"
                dist_val = float(dist_line.lstrip("/ "))
                if lines[i + 2] == "km":
                    ride["duration_min"] = duration
                    ride["distance_km"] = dist_val
                    break
            except ValueError:
                continue

    # Total - "Total" then "ETB 690.42"
    total_val = line_after("Total")
    if total_val:
        m = re.search(r"ETB\s*([\d,.]+)", total_val)
        if m:
            ride["total_etb"] = float(m.group(1).replace(",", ""))

    # Trip fare
    fare_val = line_after("Trip fare")
    if fare_val:
        m = re.search(r"ETB\s*([\d,.]+)", fare_val)
        if m:
            ride["trip_fare_etb"] = float(m.group(1).replace(",", ""))

    # Subtotal
    sub_val = line_after("Subtotal")
    if sub_val:
        m = re.search(r"ETB\s*([\d,.]+)", sub_val)
        if m:
            ride["subtotal_etb"] = float(m.group(1).replace(",", ""))

    # Pickup - "Pickup" then time then location
    pickup_idx = find_line("Pickup")
    if pickup_idx >= 0 and pickup_idx + 2 < len(lines):
        time_line = lines[pickup_idx + 1]
        if re.match(r"\d{1,2}:\d{2}:\d{2}\s*[ap]m", time_line):
            ride["pickup_time"] = time_line
            ride["pickup_location"] = lines[pickup_idx + 2]

    # Dropoff - "Dropoff" then time then location
    dropoff_idx = find_line("Dropoff")
    if dropoff_idx >= 0 and dropoff_idx + 2 < len(lines):
        time_line = lines[dropoff_idx + 1]
        if re.match(r"\d{1,2}:\d{2}:\d{2}\s*[ap]m", time_line):
            ride["dropoff_time"] = time_line
            ride["dropoff_location"] = lines[dropoff_idx + 2]

    # Driver
    driver = line_after("Driver")
    if driver:
        ride["driver"] = driver

    # Service type
    service = line_after("Service")
    if service:
        ride["service"] = service

    # Vehicle
    vehicle = line_after("Vehicle")
    if vehicle:
        ride["vehicle"] = vehicle
        parts = vehicle.split(",")
        if len(parts) >= 2:
            ride["vehicle_model"] = parts[0].strip()
            ride["vehicle_plate"] = parts[1].strip()

    # FERESMiles bonus
    for line in lines:
        m = re.search(r"bonus of\s*(\d+)\s*FERESMiles", line)
        if m:
            ride["feres_miles"] = int(m.group(1))
            break

    return ride


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    raw_path = os.path.join(script_dir, "raw_emails.json")

    with open(raw_path, "r", encoding="utf-8") as f:
        emails = json.load(f)

    rides = []
    skipped = 0

    for e in emails:
        if "receipts@feres.co" not in e.get("from", ""):
            skipped += 1
            continue

        html = e.get("html_body", "")
        if not html:
            skipped += 1
            continue

        ride = parse_ride(html)
        if ride.get("date") and ride.get("total_etb") is not None:
            rides.append(ride)
        else:
            skipped += 1
            print(f"  Warning: Could not parse email dated {e.get('date', 'unknown')}")

    # Sort by date
    from datetime import datetime
    def parse_date(d):
        try:
            return datetime.strptime(d, "%d %b %Y")
        except ValueError:
            return datetime.min

    rides.sort(key=lambda r: parse_date(r.get("date", "")))

    output_path = os.path.join(script_dir, "rides.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(rides, f, ensure_ascii=False, indent=2)

    print(f"Parsed {len(rides)} rides (skipped {skipped})")
    print(f"Output: {output_path}")

    # Quick stats
    if rides:
        total_spent = sum(r.get("total_etb", 0) for r in rides)
        total_km = sum(r.get("distance_km", 0) for r in rides)
        total_min = sum(r.get("duration_min", 0) for r in rides)
        print(f"\n=== Quick Stats ===")
        print(f"Total rides:    {len(rides)}")
        print(f"Total spent:    ETB {total_spent:,.2f}")
        print(f"Total distance: {total_km:,.1f} km")
        print(f"Total time:     {total_min:,.0f} min ({total_min/60:,.1f} hours)")
        print(f"Avg per ride:   ETB {total_spent/len(rides):,.2f}")
        print(f"Date range:     {rides[0]['date']} - {rides[-1]['date']}")


if __name__ == "__main__":
    main()
