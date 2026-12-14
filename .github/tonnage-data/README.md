# tonnage-data

Machine-written data for the Dry Cargo Ledger Panama tonnage watch. The workflow
`.github/workflows/tonnage-watch.yml` on `main` writes it every 30 minutes, after
listening to AIS for 10 minutes. Do not edit by hand.

- `panama/latest.json`: the latest snapshot.
- `panama/snapshots/YYYY-MM.jsonl`: every snapshot, one per line, one file per month.

Snapshots hold counts and timestamps only: vessels seen and waiting on the Pacific
side, in the canal and on the Atlantic side, with "bulk carriers (estimated)" and an
unclassified count. No ship names, identities, details or positions are published here.
The ships file used to classify vessels stays private in the GitHub Actions cache.

Bulker rule v1: a ship counts as a bulk carrier (estimated) only if its AIS type is
cargo (70 to 79), it is 180 to 240m long and no more than 33m wide. A ship missing a
detail the rule needs counts as unclassified instead of being guessed.

Source: Open Waters AIS (https://openwaters.io/ais/), which combines several feeds,
each under its own terms. Check them before displaying or redistributing this data.

`site/vercel.json` is only there to stop Vercel building this branch.
