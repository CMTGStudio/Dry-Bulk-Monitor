# tonnage-data

Machine-written data for the Dry Cargo Ledger Panama tonnage watch. The workflow
`.github/workflows/tonnage-watch.yml` on `main` writes it every 30 minutes. Do not
edit by hand.

- `panama/latest.json`: the latest snapshot.
- `panama/snapshots/YYYY-MM.jsonl`: every snapshot, one per line, one file per month.
- `panama/ships.json`: name, AIS type, length and beam by MMSI. It fills in over
  successive runs, because ships send their static details only every few minutes.

Snapshots hold aggregate counts only, never positions: vessels seen and waiting on the
Pacific side, in the canal and on the Atlantic side. "Bulk carriers (estimated)" uses
bulker rule v1: AIS type 70 to 79, length 180 to 240m, beam up to 33m. A ship missing a
detail the rule needs counts as unclassified instead of being guessed.

Source: Open Waters AIS (https://openwaters.io/ais/), which combines several feeds,
each under its own terms. Check them before displaying or redistributing this data.

`site/vercel.json` is only there to stop Vercel building this branch.
