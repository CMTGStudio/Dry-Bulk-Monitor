# Dry Cargo Ledger - Step 2
# Weekly dry bulk exports from the main Pilbara and Brazil iron ore ports (IMF PortWatch).

import requests
import pandas as pd

URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
       "Daily_Ports_Data/FeatureServer/0/query")

# PortWatch ID: (port name, group)
PORTS = {
    "port955":  ("Port Hedland", "Pilbara"),
    "port276":  ("Dampier",      "Pilbara"),
    "port981":  ("Port Walcott", "Pilbara"),
    "port1328": ("Tubarao",      "Brazil"),
    "port506":  ("Itaqui",       "Brazil"),
    "port2045": ("Itaguai",      "Brazil"),
}


def fetch_all():
    """Download daily data for all six ports since Jan 2025, 1,000 rows at a time."""
    ids = ",".join(f"'{p}'" for p in PORTS)
    rows, offset = [], 0
    while True:
        params = {
            "where": f"portid IN ({ids}) AND year >= 2025",
            "outFields": "date,portid,portcalls_dry_bulk,export_dry_bulk",
            "orderByFields": "ObjectId",
            "resultOffset": offset,
            "resultRecordCount": 1000,
            "f": "json",
        }
        data = requests.get(URL, params=params, timeout=60).json()
        batch = [f["attributes"] for f in data["features"]]
        rows += batch
        if len(batch) < 1000:
            break
        offset += 1000
    return pd.DataFrame(rows)


df = fetch_all()
print(f"Downloaded {len(df):,} daily rows\n")

df["date"] = pd.to_datetime(df["date"])
df["group"] = df["portid"].map(lambda p: PORTS[p][1])

# Only keep complete Monday-to-Sunday weeks
last_day = df["date"].max()
last_sunday = last_day - pd.Timedelta(days=(last_day.weekday() + 1) % 7)
df = df[df["date"] <= last_sunday]

# Add the days up into weeks, per group
weekly = (df.groupby(["group", pd.Grouper(key="date", freq="W-SUN")])
            [["export_dry_bulk", "portcalls_dry_bulk"]].sum().reset_index())

exports = weekly.pivot(index="date", columns="group", values="export_dry_bulk") / 1e6
ships = weekly.pivot(index="date", columns="group", values="portcalls_dry_bulk")
change = exports.pct_change(fill_method=None) * 100

exports.round(2).to_csv("weekly_exports.csv")   # saved for the chart in step 3

print("Weekly dry bulk exports, million tonnes (weeks run Monday to Sunday)\n")
print(f"{'Week ending':<14}{'Pilbara':>9}{'vs prev':>9}{'Brazil':>9}{'vs prev':>9}")
for week, row in exports.tail(8).iterrows():
    c = change.loc[week]
    print(f"{week:%d %b %Y}   {row['Pilbara']:>8.1f}{c['Pilbara']:>+8.1f}%"
          f"{row['Brazil']:>8.1f}{c['Brazil']:>+8.1f}%")

latest = exports.index[-1]
year_ago = latest - pd.Timedelta(weeks=52)
print(f"\nLatest full week (to {latest:%d %b}):")
for g in ["Pilbara", "Brazil"]:
    yoy = (exports.loc[latest, g] / exports.loc[year_ago, g] - 1) * 100
    print(f"  {g}: {exports.loc[latest, g]:.1f}Mt from {ships.loc[latest, g]} ships, "
          f"{change.loc[latest, g]:+.1f}% on the week before, "
          f"{yoy:+.1f}% on the same week last year")

print(f"\n(Data runs to {last_day:%d %b}; the part-week after {last_sunday:%d %b} "
      f"is left out until it's complete.)")