# union-dinner

One-off phone page: dinner for 3 near Union Station, Thursday 2026-12-17 around 6 PM.
Places open at 6 PM (or opening by 6:30) within a 15-minute walk, from one local run of `fetch.py`
(Google Places API (New), standard library only; key from env `GOOGLE_PLACES_API_KEY`, never committed).
`docs/` deploys to GitHub Pages on every push.

The shared Top 3 lives on a tiny server (`picks.py`, a copy of the one on the Oracle box at ~/union-picks)
behind Tailscale Funnel at https://jobwatch-micro.tail023af2.ts.net/picks. No key by design: anyone with the link can change the picks.
