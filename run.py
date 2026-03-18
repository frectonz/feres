#!/usr/bin/env python3
"""Fetch, parse, and visualize your Feres ride history from Gmail."""

import imaplib
import email
import os
import getpass
import json
import re
import sys
from email.header import decode_header
from html.parser import HTMLParser
from datetime import datetime
from collections import Counter, defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


# --- Fetch & Parse ---


class TextExtractor(HTMLParser):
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


def parse_ride(html):
    parser = TextExtractor()
    parser.feed(html)
    lines = [l.strip() for l in parser.get_text().split("\n") if l.strip()]

    ride = {}

    def find_line(keyword):
        for i, l in enumerate(lines):
            if keyword in l:
                return i
        return -1

    def line_after(keyword):
        idx = find_line(keyword)
        return lines[idx + 1] if idx >= 0 and idx + 1 < len(lines) else None

    def etb_after(keyword):
        val = line_after(keyword)
        if val:
            m = re.search(r"ETB\s*([\d,.]+)", val)
            if m:
                return float(m.group(1).replace(",", ""))
        return None

    # Date
    for line in lines:
        m = re.match(r"^(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4})$", line)
        if m:
            ride["date"] = m.group(1)
            break

    # Duration & distance
    for i, line in enumerate(lines):
        if line == "min" and i > 0 and i + 2 < len(lines):
            try:
                ride["duration_min"] = float(lines[i - 1])
                ride["distance_km"] = float(lines[i + 1].lstrip("/ "))
                break
            except ValueError:
                continue

    # Costs
    ride["total_etb"] = etb_after("Total")
    ride["trip_fare_etb"] = etb_after("Trip fare")

    # Pickup & Dropoff
    for label in ("Pickup", "Dropoff"):
        idx = find_line(label)
        if idx >= 0 and idx + 2 < len(lines):
            time_line = lines[idx + 1]
            if re.match(r"\d{1,2}:\d{2}:\d{2}\s*[ap]m", time_line):
                prefix = label.lower()
                ride[f"{prefix}_time"] = time_line
                ride[f"{prefix}_location"] = lines[idx + 2]

    # Driver, Service, Vehicle
    for field in ("Driver", "Service", "Vehicle"):
        val = line_after(field)
        if val:
            ride[field.lower()] = val

    return ride


def parse_date(d):
    try:
        return datetime.strptime(d, "%d %b %Y")
    except ValueError:
        return None


def fetch_and_parse(username, password):
    print("\n[1/2] Fetching emails from Gmail...")

    mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    try:
        mail.login(username, password)
        print("  Logged in.")
    except imaplib.IMAP4.error as e:
        print(f"  Login failed: {e}")
        print("  Make sure you're using an App Password, not your regular password.")
        sys.exit(1)

    mail.select('"[Gmail]/All Mail"')
    status, data = mail.search(None, '(FROM "receipts@feres.co")')
    if status != "OK" or not data[0]:
        print("  No Feres emails found.")
        mail.logout()
        sys.exit(1)

    ids = data[0].split()
    print(f"  Found {len(ids)} receipt emails. Downloading & parsing...")

    rides = []
    for i, email_id in enumerate(ids, 1):
        status, msg_data = mail.fetch(email_id, "(RFC822)")
        if status != "OK":
            continue

        msg = email.message_from_bytes(msg_data[0][1])

        # Extract HTML body
        html_body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    payload = part.get_payload(decode=True)
                    if payload:
                        html_body = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                        break
        elif msg.get_content_type() == "text/html":
            payload = msg.get_payload(decode=True)
            if payload:
                html_body = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")

        if not html_body:
            continue

        ride = parse_ride(html_body)
        if ride.get("date") and ride.get("total_etb") is not None:
            rides.append(ride)

        if i % 20 == 0 or i == len(ids):
            print(f"  [{i}/{len(ids)}]")

    mail.logout()

    rides.sort(key=lambda r: parse_date(r.get("date", "")) or datetime.min)

    # Save rides.json for reference
    with open(os.path.join(SCRIPT_DIR, "rides.json"), "w", encoding="utf-8") as f:
        json.dump(rides, f, ensure_ascii=False, indent=2)

    print(f"  Parsed {len(rides)} rides.")
    if rides:
        total_spent = sum(r.get("total_etb", 0) for r in rides)
        total_km = sum(r.get("distance_km", 0) for r in rides)
        print(f"  Total spent: ETB {total_spent:,.0f} | Distance: {total_km:,.0f} km")
        print(f"  Range: {rides[0]['date']} - {rides[-1]['date']}")

    return rides


# --- Visualize ---


def generate_dashboard(rides):
    total_rides = len(rides)
    total_spent = sum(r.get("total_etb", 0) for r in rides)
    total_km = sum(r.get("distance_km", 0) for r in rides)
    total_min = sum(r.get("duration_min", 0) for r in rides)
    avg_cost = total_spent / total_rides if total_rides else 0
    avg_km = total_km / total_rides if total_rides else 0
    avg_min = total_min / total_rides if total_rides else 0
    cost_per_km = total_spent / total_km if total_km else 0

    dates = [parse_date(r["date"]) for r in rides if parse_date(r["date"])]
    date_range_start = min(dates).strftime("%b %Y") if dates else "N/A"
    date_range_end = max(dates).strftime("%b %Y") if dates else "N/A"

    monthly_spend = defaultdict(float)
    monthly_count = defaultdict(int)
    monthly_km = defaultdict(float)
    for r in rides:
        dt = parse_date(r["date"])
        if dt:
            key = dt.strftime("%Y-%m")
            monthly_spend[key] += r.get("total_etb", 0)
            monthly_count[key] += 1
            monthly_km[key] += r.get("distance_km", 0)

    sorted_months = sorted(monthly_spend.keys())
    month_labels = [datetime.strptime(m, "%Y-%m").strftime("%b %Y") for m in sorted_months]
    month_spend_vals = [round(monthly_spend[m], 2) for m in sorted_months]
    month_count_vals = [monthly_count[m] for m in sorted_months]
    month_km_vals = [round(monthly_km[m], 1) for m in sorted_months]

    dow_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    dow_count = defaultdict(int)
    for r in rides:
        dt = parse_date(r["date"])
        if dt:
            dow_count[dt.weekday()] += 1
    dow_count_vals = [dow_count.get(i, 0) for i in range(7)]

    hour_count = defaultdict(int)
    for r in rides:
        pt = r.get("pickup_time", "")
        try:
            t = datetime.strptime(pt.strip(), "%I:%M:%S %p")
            hour_count[t.hour] += 1
        except ValueError:
            continue
    hour_labels = [f"{h:02d}:00" for h in range(24)]
    hour_vals = [hour_count.get(h, 0) for h in range(24)]

    dropoff_counter = Counter()
    for r in rides:
        loc = r.get("dropoff_location", "").strip()
        if loc and loc != "Driver":
            dropoff_counter[loc] += 1
    top_dropoffs = dropoff_counter.most_common(15)
    dropoff_labels = [d[0][:40] for d in top_dropoffs]
    dropoff_vals = [d[1] for d in top_dropoffs]

    service_counter = Counter()
    for r in rides:
        svc = r.get("service", "Unknown")
        if svc.startswith("Vehicle:"):
            svc = "Other"
        service_counter[svc] += 1
    service_labels = [s[0] for s in service_counter.most_common()]
    service_vals = [s[1] for s in service_counter.most_common()]

    costs = [r.get("total_etb", 0) for r in rides]
    cost_bins = list(range(0, int(max(costs)) + 200, 100))
    cost_hist = [0] * (len(cost_bins) - 1)
    for c in costs:
        for i in range(len(cost_bins) - 1):
            if cost_bins[i] <= c < cost_bins[i + 1]:
                cost_hist[i] += 1
                break
    cost_bin_labels = [f"{cost_bins[i]}-{cost_bins[i+1]}" for i in range(len(cost_bins) - 1)]

    distances = [r.get("distance_km", 0) for r in rides if r.get("distance_km")]
    dist_bins = list(range(0, int(max(distances)) + 5, 3))
    dist_hist = [0] * (len(dist_bins) - 1)
    for d in distances:
        for i in range(len(dist_bins) - 1):
            if dist_bins[i] <= d < dist_bins[i + 1]:
                dist_hist[i] += 1
                break
    dist_bin_labels = [f"{dist_bins[i]}-{dist_bins[i+1]}" for i in range(len(dist_bins) - 1)]

    driver_counter = Counter(r.get("driver", "Unknown") for r in rides)
    top_drivers = driver_counter.most_common(10)
    driver_labels = [d[0][:30] for d in top_drivers]
    driver_vals = [d[1] for d in top_drivers]

    cumulative = []
    running = 0
    for r in rides:
        running += 1
        dt = parse_date(r["date"])
        if dt:
            cumulative.append({"x": dt.strftime("%Y-%m-%d"), "y": running})

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Feres Ride History Dashboard</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.6/dist/chart.umd.min.js"></script>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0a0a0f;
            color: #e0e0e0;
            padding: 20px;
        }}
        h1 {{
            text-align: center;
            font-size: 2em;
            margin-bottom: 8px;
            color: #fff;
        }}
        .subtitle {{
            text-align: center;
            color: #888;
            margin-bottom: 30px;
            font-size: 0.95em;
        }}
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 16px;
            margin-bottom: 30px;
        }}
        .stat-card {{
            background: #16161f;
            border: 1px solid #2a2a3a;
            border-radius: 12px;
            padding: 20px;
            text-align: center;
        }}
        .stat-value {{
            font-size: 1.8em;
            font-weight: 700;
            color: #4fc3f7;
        }}
        .stat-label {{
            font-size: 0.85em;
            color: #888;
            margin-top: 4px;
        }}
        .charts-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(500px, 1fr));
            gap: 20px;
        }}
        .chart-card {{
            background: #16161f;
            border: 1px solid #2a2a3a;
            border-radius: 12px;
            padding: 20px;
        }}
        .chart-card h3 {{
            margin-bottom: 15px;
            font-size: 1.1em;
            color: #ccc;
        }}
        .chart-card.full-width {{
            grid-column: 1 / -1;
        }}
        canvas {{
            max-height: 350px;
        }}
        .table-container {{
            max-height: 400px;
            overflow-y: auto;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85em;
        }}
        th, td {{
            padding: 8px 12px;
            text-align: left;
            border-bottom: 1px solid #2a2a3a;
        }}
        th {{
            color: #4fc3f7;
            position: sticky;
            top: 0;
            background: #16161f;
        }}
        tr:hover td {{
            background: #1e1e2f;
        }}
        @media (max-width: 600px) {{
            .charts-grid {{ grid-template-columns: 1fr; }}
            .stats-grid {{ grid-template-columns: repeat(2, 1fr); }}
        }}
    </style>
</head>
<body>
    <h1>FERES Ride History</h1>
    <p class="subtitle">{date_range_start} &mdash; {date_range_end} &middot; {total_rides} rides</p>

    <div class="stats-grid">
        <div class="stat-card">
            <div class="stat-value">{total_rides}</div>
            <div class="stat-label">Total Rides</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">ETB {total_spent:,.0f}</div>
            <div class="stat-label">Total Spent</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{total_km:,.0f} km</div>
            <div class="stat-label">Total Distance</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{total_min/60:,.0f} hrs</div>
            <div class="stat-label">Total Time</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">ETB {avg_cost:,.0f}</div>
            <div class="stat-label">Avg Cost / Ride</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{avg_km:,.1f} km</div>
            <div class="stat-label">Avg Distance / Ride</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{avg_min:,.0f} min</div>
            <div class="stat-label">Avg Duration / Ride</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">ETB {cost_per_km:,.1f}</div>
            <div class="stat-label">Cost / km</div>
        </div>
    </div>

    <div class="charts-grid">
        <div class="chart-card full-width">
            <h3>Monthly Spending (ETB)</h3>
            <canvas id="monthlySpend"></canvas>
        </div>

        <div class="chart-card">
            <h3>Rides per Month</h3>
            <canvas id="monthlyCount"></canvas>
        </div>

        <div class="chart-card">
            <h3>Monthly Distance (km)</h3>
            <canvas id="monthlyKm"></canvas>
        </div>

        <div class="chart-card">
            <h3>Rides by Day of Week</h3>
            <canvas id="dowChart"></canvas>
        </div>

        <div class="chart-card">
            <h3>Rides by Hour of Day</h3>
            <canvas id="hourChart"></canvas>
        </div>

        <div class="chart-card">
            <h3>Cost Distribution (ETB)</h3>
            <canvas id="costHist"></canvas>
        </div>

        <div class="chart-card">
            <h3>Distance Distribution (km)</h3>
            <canvas id="distHist"></canvas>
        </div>

        <div class="chart-card">
            <h3>Service Type Breakdown</h3>
            <canvas id="serviceChart"></canvas>
        </div>

        <div class="chart-card">
            <h3>Top Drivers</h3>
            <canvas id="driverChart"></canvas>
        </div>

        <div class="chart-card full-width">
            <h3>Top Dropoff Locations</h3>
            <canvas id="dropoffChart"></canvas>
        </div>

        <div class="chart-card full-width">
            <h3>Cumulative Rides Over Time</h3>
            <canvas id="cumulativeChart"></canvas>
        </div>

        <div class="chart-card full-width">
            <h3>All Rides</h3>
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th>#</th>
                            <th>Date</th>
                            <th>Pickup</th>
                            <th>Dropoff</th>
                            <th>Cost (ETB)</th>
                            <th>Distance</th>
                            <th>Duration</th>
                            <th>Service</th>
                        </tr>
                    </thead>
                    <tbody>
"""

    for i, r in enumerate(rides, 1):
        html += f"""                        <tr>
                            <td>{i}</td>
                            <td>{r.get('date', '')}</td>
                            <td>{r.get('pickup_location', '')[:35]}</td>
                            <td>{r.get('dropoff_location', '')[:35]}</td>
                            <td>{r.get('total_etb', 0):,.2f}</td>
                            <td>{r.get('distance_km', 0):.1f} km</td>
                            <td>{r.get('duration_min', 0):.0f} min</td>
                            <td>{r.get('service', '')}</td>
                        </tr>
"""

    html += f"""                    </tbody>
                </table>
            </div>
        </div>
    </div>

    <script>
    Chart.defaults.color = '#999';
    Chart.defaults.borderColor = '#2a2a3a';

    const accent = '#4fc3f7';
    const accent2 = '#81c784';
    const accent3 = '#ffb74d';

    new Chart(document.getElementById('monthlySpend'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(month_labels)},
            datasets: [{{ label: 'ETB Spent', data: {json.dumps(month_spend_vals)}, backgroundColor: accent + '99', borderColor: accent, borderWidth: 1 }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('monthlyCount'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(month_labels)},
            datasets: [{{ label: 'Rides', data: {json.dumps(month_count_vals)}, backgroundColor: accent2 + '99', borderColor: accent2, borderWidth: 1 }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('monthlyKm'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(month_labels)},
            datasets: [{{ label: 'km', data: {json.dumps(month_km_vals)}, backgroundColor: accent3 + '99', borderColor: accent3, borderWidth: 1 }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('dowChart'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(dow_names)},
            datasets: [{{
                label: 'Rides', data: {json.dumps(dow_count_vals)},
                backgroundColor: ['#ef5350','#ab47bc','#5c6bc0','#29b6f6','#26a69a','#66bb6a','#ffa726'].map(c => c + '99'),
                borderColor: ['#ef5350','#ab47bc','#5c6bc0','#29b6f6','#26a69a','#66bb6a','#ffa726'],
                borderWidth: 1
            }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('hourChart'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(hour_labels)},
            datasets: [{{ label: 'Rides', data: {json.dumps(hour_vals)}, backgroundColor: accent + '77', borderColor: accent, borderWidth: 1 }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('costHist'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(cost_bin_labels)},
            datasets: [{{ label: 'Rides', data: {json.dumps(cost_hist)}, backgroundColor: '#e5737399', borderColor: '#e57373', borderWidth: 1 }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('distHist'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(dist_bin_labels)},
            datasets: [{{ label: 'Rides', data: {json.dumps(dist_hist)}, backgroundColor: accent2 + '99', borderColor: accent2, borderWidth: 1 }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('serviceChart'), {{
        type: 'doughnut',
        data: {{
            labels: {json.dumps(service_labels)},
            datasets: [{{ data: {json.dumps(service_vals)}, backgroundColor: ['#4fc3f7','#81c784','#ffb74d','#e57373','#ba68c8','#4db6ac'], borderWidth: 0 }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ position: 'right' }} }} }}
    }});

    new Chart(document.getElementById('driverChart'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(driver_labels)},
            datasets: [{{ label: 'Rides', data: {json.dumps(driver_vals)}, backgroundColor: '#ba68c899', borderColor: '#ba68c8', borderWidth: 1 }}]
        }},
        options: {{ responsive: true, indexAxis: 'y', plugins: {{ legend: {{ display: false }} }}, scales: {{ x: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('dropoffChart'), {{
        type: 'bar',
        data: {{
            labels: {json.dumps(dropoff_labels)},
            datasets: [{{ label: 'Rides', data: {json.dumps(dropoff_vals)}, backgroundColor: accent3 + '99', borderColor: accent3, borderWidth: 1 }}]
        }},
        options: {{ responsive: true, indexAxis: 'y', plugins: {{ legend: {{ display: false }} }}, scales: {{ x: {{ beginAtZero: true }} }} }}
    }});

    new Chart(document.getElementById('cumulativeChart'), {{
        type: 'line',
        data: {{
            labels: {json.dumps([c["x"] for c in cumulative])},
            datasets: [{{
                label: 'Cumulative Rides',
                data: {json.dumps([c["y"] for c in cumulative])},
                borderColor: accent, backgroundColor: accent + '22',
                fill: true, tension: 0.3, pointRadius: 2
            }}]
        }},
        options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ x: {{ ticks: {{ maxTicksLimit: 12 }} }}, y: {{ beginAtZero: true }} }} }}
    }});
    </script>
</body>
</html>"""

    return html


# --- Main ---


def main():
    print("=== Feres Ride History ===\n")

    print("First, you'll need a Gmail App Password.")
    print("Go to: https://myaccount.google.com/apppasswords")
    print("(You may need to enable 2-Step Verification first)")
    print('Create an App Password for "Mail" and copy the 16-character code.\n')

    username = input("Gmail address: ").strip()
    password = getpass.getpass("App Password: ").strip()

    if not username or not password:
        print("Both fields are required.")
        sys.exit(1)

    rides = fetch_and_parse(username, password)

    if not rides:
        print("\nNo rides to visualize.")
        sys.exit(1)

    print("\n[2/2] Generating dashboard...")
    html = generate_dashboard(rides)

    output_path = os.path.join(SCRIPT_DIR, "dashboard.html")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"  Saved to: {output_path}")
    print(f"\nDone! Open dashboard.html in your browser.")


if __name__ == "__main__":
    main()
