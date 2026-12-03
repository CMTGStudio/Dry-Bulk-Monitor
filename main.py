# Dry Bulk Monitor - Step 1
# Pulls the last 14 days of dry bulk activity at Port Hedland from IMF PortWatch.

import requests

# PortWatch's public data service (daily figures for every port)
URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
       "Daily_Ports_Data/FeatureServer/0/query")

PORT_ID = "port955"  # Port Hedland's ID in PortWatch

params = {
    "where": f"portid='{PORT_ID}'",
    "outFields": "date,portname,portcalls_dry_bulk,export_dry_bulk",
    "orderByFields": "date DESC",   # newest first
    "resultRecordCount": 14,        # last 14 days
    "f": "json",
}

response = requests.get(URL, params=params, timeout=30)
rows = [feature["attributes"] for feature in response.json()["features"]]

print(f"Port Hedland: dry bulk, last {len(rows)} days\n")
print(f"{'Date':<12}{'Ships':>7}{'Exports (t)':>14}")
for row in rows:
    print(f"{row['date']:<12}{row['portcalls_dry_bulk']:>7}{row['export_dry_bulk']:>14,.0f}")

last_7 = rows[:7]
total_t = sum(r["export_dry_bulk"] for r in last_7)
total_ships = sum(r["portcalls_dry_bulk"] for r in last_7)
print(f"\nLast 7 days: {total_ships} ships, {total_t / 1e6:.1f} million tonnes")