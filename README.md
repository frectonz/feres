# Feres Ride History Visualizer

Export your [Feres](https://feres.co) ride-hailing receipts from Gmail and visualize your ride history in an interactive dashboard.

No external Python packages needed — uses only the standard library.

## Setup

### 1. Get a Gmail App Password

You need an App Password to let the script read your emails:

1. Go to https://myaccount.google.com/apppasswords
2. You may need to enable [2-Step Verification](https://myaccount.google.com/signinoptions/two-step-verification) first
3. Create an app password for "Mail"
4. Copy the 16-character password (ignore the spaces)

### 2. Run It

```bash
git clone <this-repo>
cd feres
GMAIL_USER="you@gmail.com" GMAIL_APP_PASSWORD="xxxx xxxx xxxx xxxx" python3 run.py
```

That's it. This will:
1. Connect to your Gmail and download all Feres receipt emails
2. Parse each receipt to extract ride data
3. Generate `dashboard.html` — open it in your browser

## Dashboard

The dashboard shows:
- Total spending, distance, and ride count
- Monthly spending and ride trends
- Day-of-week and hour-of-day patterns
- Cost and distance distributions
- Top destinations and drivers
- Service type breakdown
- Full table of every ride

## Running Steps Individually

You can also run each step separately:

```bash
# Fetch emails from Gmail
GMAIL_USER="you@gmail.com" GMAIL_APP_PASSWORD="xxxx" python3 fetch.py

# Parse ride data from fetched emails
python3 parse.py

# Generate the dashboard
python3 visualize.py
```

## How It Works

- `fetch.py` — Connects to Gmail via IMAP, searches for emails from `receipts@feres.co`, saves raw `.eml` files and a `raw_emails.json`
- `parse.py` — Extracts structured data (date, cost, distance, duration, pickup/dropoff, driver, vehicle, service type) from each receipt and saves to `rides.json`
- `visualize.py` — Generates a self-contained `dashboard.html` with Chart.js
- `run.py` — Runs all three steps in sequence

## Notes

- Your App Password is only used for IMAP access and is never stored
- All data stays local — nothing is sent to any external service
- The dashboard is a single HTML file you can open offline
