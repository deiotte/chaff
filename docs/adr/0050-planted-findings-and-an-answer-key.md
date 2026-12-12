# ADR-0050: Planted findings and an answer key

- Status: Accepted
- Owner: Karl (implemented by Claude Code)
- Date: 2026-12-12

## Context
Karl wants to test-drive a data analysis platform with an "analytical capture
the flag": a dataset with a known number of planted findings, and a score for
how many a team finds. Chaff made the haystack well but could not place a
needle. Every row was random, so a finding was whatever the rates happened to
produce, counted after the fact. The MissionOps v0 data set hit exactly this:
its README reports "11 expired qualifications" because that is what came out.
An exercise needs the reverse: the findings are decided first, the data is
built around them, and the answer key is exact.

Telling the story also needed two time tools Chaff lacked. MissionOps carried
dates as integers on a 28-day calendar because there was no "date plus N
days", and nothing could make logins cluster on another country's office hours.

Different source systems also hand over different files. A platform that says
it ingests "everything" should be fed HR as a spreadsheet and logs as NDJSON,
not one format for every table.

## Decision
1. **Plants.** `plants` on the spec (primary table) and on each `TableSpec`:
   a list of `{cells, tags}`. `cells` fixes the values that make the row a
   finding; every other column is generated as usual. Plants land at seeded
   positions spread through the table, taken from their own rng keyed by
   seed and table name, so the main stream is undisturbed and **a spec without
   plants is byte-identical to before** (pinned by a test).
2. **Generators may `pin`.** A generator can expose `fn.pin(ctx, params, value)`
   to hear about a planted value. `fk` uses it to find the parent the plant
   names, so `parent` columns and `"fk.column"` date bounds read through a
   planted row as they would a drawn one. A planted fk naming no parent fails
   loudly. The engine only calls the hook; it knows nothing about fks (INV-4).
3. **Flags and the answer key.** `flags` lists findings (`kind: flag`) and
   decoys (`kind: decoy`) with points and an optional tier. Plants tag the
   flags they prove. Generation writes `<name>-answer-key.json` beside the
   data, never inside it: each flag with its evidence rows exactly as output
   (hidden columns gone) and their 0-based row positions. The CLI writes it
   through the sink; the API download becomes a zip holding data plus key.
   A streaming sink is refused rather than silently losing the key.
4. **Load-time checks.** A plant cell naming an unknown column, a tag naming
   no flag, a flag no plant proves, a duplicate flag id, or plants on an
   entity spec all fail at load with a precise message.
5. **`date_offset`.** `{"base": col, "min", "max", "unit"}` moves a date or
   timestamp by a bounded random amount in days, hours, minutes or seconds,
   on the real calendar. `base` may read through an fk.
6. **`timestamp_hours`.** A timestamp in a window, weighted by 24 hour-of-day
   and 7 day-of-week weights. Day weights are cached per column in the table
   memo, so 200k rows stay fast.
7. **Per-table formats.** `TableSpec.output` overrides the spec's format for
   that table. Each table still encodes as an ordinary single-table view
   (INV-2).

8. **Crossing parents with values.** fk `{"each": true, "times": n}` gives n
   consecutive child rows per parent, and `choice` `{"cycle": true}` walks its
   values in row order. Together: every employee crossed with every payday,
   with no duplicate paycheck that a player would rightly flag as fraud. Both
   draw no entropy. Don't put plants in such a table: a plant takes a row
   slot and shifts the alignment.

The UI has no editor for plants, flags or per-table formats yet. Per ADR-0020
it carries them as loaded, by table name, so they survive a trip through the
page; the round-trip browser test covers the new preset.

## Consequences
- Example: `examples/planted_findings.json`, two flags and a decoy across a
  CSV, an NDJSON and a CSV table.
- An exercise's answer key is a generated artifact. It must not be committed
  where players can read it; that is the exercise repo's problem, and the
  receipt says so.
- Planted rows are visible in `/preview`. The preview is for the spec's
  author, who wrote them.
- Not done: noise that accidentally matches a flag (two random people sharing
  an address) is not detected here. An exercise should run a collision check
  over its own output; that check knows the story and the engine doesn't.
- INV-5 holds: this is for demos and platform evaluation, not training data.
