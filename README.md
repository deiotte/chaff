# chaff

**Build a test dataset and keep the answer key.**

Can your analysts spot three people who share a laptop delivery address and a VPN
source IP? Can they explain why a fourth unusual delivery deserves a closer look
but doesn’t establish the same connection?

chaff generates synthetic records and event feeds from a JSON spec. You choose
which facts must be true, which values can vary, and what the evaluator gets to
see. Use the same approach to test a migration with known defects or compare
two sensor feeds against a common timeline. No production export is required.

The browser, CLI and Python library share one engine. chaff supplies the test
inputs. Your team runs the analysis, checks the evidence and decides what passes.
It’s designed for trusted operators building demos and tests. Production data
masking and ML training data are outside its scope.

## Run the exercise

From a Linux shell with Git and Python 3.10+ (CI uses 3.12), install the core
package and run the [planted findings preset](examples/planted_findings.json).

```bash
git clone https://github.com/deiotte/chaff.git
cd chaff
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
chaff validate examples/planted_findings.json
chaff generate examples/planted_findings.json
```

Give the analyst **only the first three files**. Ask which staff members appear
connected and what evidence supports that conclusion.

| File in `out/` | Contents | Audience |
|---|---|---|
| `staff.csv` | 120 employee records with home addresses | Analyst |
| `laptop_shipments.ndjson` | 120 shipments with delivery addresses | Analyst |
| `vpn_logins.csv` | 1,500 logins with timestamps and source IPs | Analyst |
| `staff-answer-key.json` | Two scored findings worth three points in total, plus a decoy | Evaluator |

<details>
<summary>Evaluator walkthrough and expected results</summary>

Join the files on `emp_id`. Compare each shipment with the employee’s home
address, then check whether the same people share a login source.

| Finding | Evidence | Score |
|---|---|---|
| F1 | E-9101, E-9102 and E-9103 all received laptops at 77 Quiet Hollow Ln | 1 |
| F2 | The same three accounts logged in from 203.0.113.77 on October 6–7, 2025 | 2 |
| D1 | E-9104 received a laptop at 4 Lakeview Cabin Rd. The scenario marks this as approved. | Decoy |

The approval comes from the scenario. The analyst can flag the unusual shipment
and request confirmation. The shipment record alone cannot establish approval.

```bash
python -m json.tool out/staff-answer-key.json
```

Each evidence entry gives the table, zero-based data row and visible cells.
The key describes what the author planted. Background rows can accidentally
match a clue. Check the generated files for extra matches before scoring a team.

</details>

### Make it your own

1. Copy the preset. Set `plants` to pin specific cells in selected rows.
   chaff fills the remaining cells and uses the seed to place each row.
2. Define `flags` for findings and decoys. Tag rows across tables with the same
   flag ID to collect their evidence together.
3. Set a table’s `output` to override the dataset default. Here the shipment
   table requests NDJSON while staff and logins inherit CSV.
4. Generate again and review the key. Keep the spec, preview and full download
   ZIP with the evaluator. They can all reveal the answers.

Edit these fields in JSON. The UI preserves plants, flags and table formats
but has no dedicated editors for them. Flagged specs require batch output so
the key travels with the data. See [the design and limits](docs/adr/0050-planted-findings-and-an-answer-key.md)
and [regression tests](tests/test_plants.py).

## Choose the fixture your test needs

| Test | Start with | Implemented behaviour |
|---|---|---|
| Related business records | [retail_orders](examples/retail_orders.json) | Customers, orders, and lines generated in dependency order |
| Court case integration | [case_management](examples/case_management.json) | Eight linked tables. Child dates bounded by the case. Hearings use its judge. Magistrates match the court |
| Legacy migration | [legacy_migration](examples/legacy_migration.json) | Dirty extracts, hidden clean helpers, separate answer keys, fixed-width output and copybook-style layouts |
| Stateful records | [order_lifecycle](examples/order_lifecycle.json) | Stable entities advancing through seeded lifecycle states |
| Derived values | [orders_with_totals](examples/orders_with_totals.json) | Totals from earlier cells using a bounded expression interpreter |
| Linked geography | [crm_contacts_geo](examples/crm_contacts_geo.json) | Country-anchored geography, currency, and timezone values |
| TAK map input | [cot_tracks](examples/cot_tracks.json) | CoT XML position events. See the [TAK runbook](docs/TAK.md) |
| Cross-sensor correlation | [correlated_multikind](examples/correlated_multikind.json) | One scene as CoT and VMTI, different local IDs, a separate truth file |
| Plausible but wrong sensor reports | [displaced_parent](examples/displaced_parent.json), [mislabelled_units](examples/mislabelled_units.json), [skewed_clock](examples/skewed_clock.json) | Deliberate frame-centre, numeric-scale, and clock faults that require comparison with truth |
| Find-the-findings exercise | [planted_findings](examples/planted_findings.json) | Hand-written rows planted among generated ones, flags and decoys, an answer key beside the data, a different format per table ([ADR-0050](docs/adr/0050-planted-findings-and-an-answer-key.md)) |
| Plant sample/write feed | [cps_case_feed](examples/cps_case_feed.json) | Scheduled setpoints and defrost windows, a lagging temperature, and `cps-feed/1` JSON lines |

## A migration test with an answer key

Suppose you are replacing a case system. Clean random rows will not test whether
your importer handles duplicate case numbers, two-digit years, damaged names,
retired status codes, or docket entries pointing at nonexistent cases.

Generate CSV extracts from the same checkout.

```bash
chaff generate examples/legacy_migration.json --format csv
```

The supplied spec writes four files.

| File | Rows | Give it to |
|---|---:|---|
| `out/legacy_cases.csv` | 2,000 | Your importer: case records with seeded defects |
| `out/legacy_docket.csv` | 6,000 | Your importer: related docket records, including orphans |
| `out/answer_key_cases.csv` | 2,000 | Your evaluator: expected values, defect flags, and intended actions |
| `out/answer_key_docket.csv` | 6,000 | Your evaluator: expected dates/descriptions and orphan flags |

Answer-key rows align one-for-one with their source rows. Hidden columns hold
clean values during generation so later columns and answer-key tables can read
them. Those helper cells do not appear in the extracts. Keep the answer keys
apart from what the importer receives.

Omit `--format csv` for fixed-width `.txt` files. Use
`--format fixed_width_layout` for corresponding `.cpy` layout descriptions.
All four tables in this preset inherit the default format.
These are synthetic migration fixtures, not an actual court's export format or
an authoritative migration policy. Your importer and evaluator still own the
transformation, reconciliation, and acceptance decision.

## Simulate a refrigeration feed

```bash
chaff generate examples/cps_case_feed.json
```

This preset writes `out/cps_case_feed.jsonl`: one refrigerated case over 288
five-minute snapshots, producing 288 temperature samples and two setpoint writes.
`schedule` applies UTC time-of-day rules. `follow` moves temperature toward its
target with optional noise and a lift during defrost. Keep each schedule's
`base_time` and `interval_seconds` aligned with the output options.

The format emits nested `cps-feed/1` events with equipment/tag identifiers and
metadata. A `protocol_ref` such as `bacnet:…` is a label. chaff does not implement
a BACnet/Modbus wire encoder, run a controller, detect attacks, or learn safe
operating bands. A consuming adapter owns protocol encoding/decoding and any
decision. See [ADR-0045](docs/adr/0045-plant-feeds-schedule-follow-and-cps-feed.md).

**Historian compression is proposed, not implemented.**
[ADR-0046](docs/adr/0046-a-historian-is-a-whole-run-format-that-stores-only-what-moved-past-its-deadband.md)
describes a future `cps_history` whole-run format with per-tag deadbands,
contexts, and flags. There is no registered encoder or history preset yet.
The learner's answer key is also future work.

## Run the browser UI

From the same checkout with the virtual environment active, install the API and start the server.

```bash
python -m pip install -e '.[api]'
uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Open [localhost:8000](http://localhost:8000), choose a **Library** preset,
then **Preview** and **Download**. Related tables download together as a ZIP.
Use **+ Related table** or **+ Time series** to build a new spec.

Run `chaff registry` to check available formats and destinations. Add
`.[formats-extra]` for XLSX, Parquet and Avro or `.[kafka]` for Kafka.
Run `python -m pip install -e '.[all]'` for all extras used at runtime.
The core install already supports HTTP, MQTT, TCP and UDP.

### Docker

With Git and Docker Compose available:

```bash
git clone https://github.com/deiotte/chaff.git
cd chaff
docker compose up --build
```

Open [localhost:8000](http://localhost:8000). Compose publishes the web port on
loopback by default. Stop with `Ctrl+C`. Saved specs persist in `./spec-library`
and CLI file output can use `./out`. UI downloads go to your browser.

The default image includes API, streaming, and Anthropic/OpenAI dependencies.
For XLSX/Parquet/Avro, copy `.env.example` to `.env`, set the following, and rebuild.

```dotenv
CHAFF_EXTRAS=api,formats-extra,streaming,nl,nl-openai
```

### Windows and macOS

[Release downloads](https://github.com/deiotte/chaff/releases/latest) provide
`chaff.exe`, a per-user `chaff.msi` installer, and `chaff-macos.zip` containing
`chaff.app`. The macOS build targets the runner's native architecture, currently
Apple Silicon, rather than a universal Intel/ARM bundle. Each app opens the
browser UI. **Quit chaff** stops its local server.

Check the [release tag](https://github.com/deiotte/chaff/releases) for the
source included in each build. Use the checkout above for current examples.
Desktop bundles include extra file formats and
Anthropic/OpenAI drafting, and can stream over HTTP, MQTT, TCP, and UDP. They
omit the Kafka client and Google drafting.
Unsigned packages can trigger OS warnings.

[How releases build and attach the desktop files](docs/RELEASING.md) explains
the `v*` tag trigger, manual rebuilds, signing, and current version-label limits.

## One spec, one engine

`chaff validate` checks the spec structure. Generate a small sample to check generator settings and delivery.

1. The UI, CLI, or Python caller supplies a `DatasetSpec`.
2. The engine generates flat rows, resolves tables in dependency order, or
   advances stable entities through ticks. Related-table and entity modes
   cannot be combined in one spec.
3. A pure encoder turns records into bytes. A sink writes or delivers them.
   The API can instead return a download or serve a WebSocket.

Columns declare a registered generator and its parameters. `derived` reads
earlier cells. `fk` selects a parent. `parent` copies from that selected row.
Foreign-key filters support equality (`where`/`match`), and dates can use
`after`/`before` references. A filter with no qualifying parent yields null.
`hidden: true` keeps a generated helper cell out of public output.

Use CLI overrides to change the seed, row count, destination or default format.

```bash
chaff generate examples/crm_contacts.json --seed 7 --rows 50 --out out/small.csv
chaff generate examples/legacy_migration.json --format fixed_width_layout
```

For exact replay, preserve the spec, explicit seed, chaff revision, and dependency
versions. Tests compare repeated seeded output byte-for-byte, including file
metadata. Dependency or code upgrades can change those bytes. Time-limited live
runs also depend on runtime speed for their final record count.

### Formats and delivery

| Formats | Files/downloads | Push streams | Encoding dependencies |
|---|---|---|---|
| CSV, JSON, NDJSON, CoT, `cps_feed` | Yes | Yes | Standard library |
| VMTI KLV (`klv`, `klv0601`) | Yes | One target per packet | Standard library |
| TSV, SQL, XML, `fixed_width`, `fixed_width_layout` | Yes | Not implemented | Standard library |
| XLSX, Parquet, Avro | Yes | Not implemented | `formats-extra` |

Sinks are `file`, `http`, `kafka`, `mqtt`, `tcp`, and `udp`. HTTP and MQTT work
from a plain install. Kafka needs the `kafka` extra
([ADR-0047](docs/adr/0047-pure-python-sinks-ship-in-core-kafka-stays-opt-in.md)).
TCP/UDP use raw sockets with no TLS or authentication.
Streaming JSON encodes individual records rather than a batch array.
Multi-table and multi-observer runs are file/batch-only. KLV `frame_column`
mode groups several targets per frame and refuses push streaming.

The UI's **Stream** tab can **View live** over `/stream` or **Push** via a
background `/stream/jobs` job. Jobs require record/time bounds. Status counts
records handed to the sink, not downstream acceptance. With `cps_feed`, one
snapshot can encode several event lines, so a record cap is not an event-line
cap. Stop and duration limits cannot forcibly interrupt blocked sink I/O.
See [operating controls](docs/OPERATIONS.md#live-streams).

### Sensor formats and truth

Standalone `klv` emits MISB ST 0903.6 VMTI. `klv0601` embeds it as Item 74 in a
minimal ST 0601 parent. This is not a general UAS Datalink encoder.
[vmti_frames](examples/vmti_frames.json) exercises multiple targets per frame.
[vmti_embedded](examples/vmti_embedded.json) includes frames missing required
centre metadata.

Observer scenes write one feed per observer and a separate `-truth.json` with
identity mappings, positions, speed/course values, event times, declared clock
offsets, and error radii. Use that answer key in the evaluator, never as input
to the receiving system. Local tests pin framing, checksums, mappings, and
reference vectors. ADRs describe separate-consumer decode results. That consumer
and its interoperability gate are not part of `make check`.

## Trust and current limits

- **Access:** without `CHAFF_API_TOKEN`, functional routes serve loopback
  callers only. With a token, all callers must provide it. The bootstrap UI,
  favicon, and license routes stay public. Set a token behind a reverse proxy.
  Use HTTPS remotely. Browser WebSocket tokens appear in query parameters.
- **Destinations and credentials:** push jobs check egress policy. The trusted
  CLI does not. Saved specs reject recognised literal sink secrets, but push
  jobs still lack equivalent rejection/redaction and environment-placeholder
  resolution. Credential-bearing URLs can leak through job status/errors.
- **Resource controls:** row caps, stream caps, connection admission, and draft
  budgets are specific protections, not service-wide isolation. Batch output
  materialises in memory. Jobs and rate state are per-process/in-memory, with
  no tenant accounts, per-job ownership, durable history, or multi-worker coordination.
- **Output:** CSV/TSV formula guards, XLSX text typing, and SQL quoting cover
  specific consumer hazards. Inspect generated SQL and import behaviour.
  Hidden columns are an output-shaping feature, not a secret-storage boundary.
- **Realism:** motion is degrees per tick. Reported speed is separate from
  displacement. There are no scripted routes, visibility/outage/reacquisition
  models, or coordinated live multi-observer feeds. The plant's first-order
  lag is a fixture, not validated equipment physics. chaff does not anonymise
  production data or provide general malformed-input fuzzing.

[Operating chaff](docs/OPERATIONS.md) preserves the detailed access/egress rules,
default ceilings, broker fixture setup, output guards, troubleshooting, and
residual risks. [TAK integration](docs/TAK.md) covers live event time, pacing,
plaintext test inputs, TLS relays, and receiver-side verification.

Optional **Describe it in English** drafting uses Anthropic, OpenAI, or Google
to propose a spec for review. Generation still runs in the deterministic engine.
It needs the provider's extra/key, while ordinary generation needs neither.
Pasted keys persist in browser `localStorage` and pass through the chaff server
to the provider. See [drafting setup and budgets](docs/OPERATIONS.md#optional-ai-assisted-spec-drafting).

## Engineering evidence

Run the repository checks with your virtual environment active.

```bash
python -m pip install -e '.[dev,dev-browser,all]'
python -m playwright install chromium
CHAFF_REQUIRE_BROWSER_TESTS=1 make check
make examples
```

The [plant tests](tests/test_plants.py) check seeded placement, parent lookups, mixed formats, key contents and refusal to stream flagged specs.

`make check` runs tests and validates the example specs. Tests also generate and
encode shipped presets, verify parent/child consistency and migration defect
flags, compare seeded bytes, exercise auth/egress/budgets, and drive the real UI
to check whole-spec preservation. Browser tests skip locally without a browser.
CI requires them and the network-dependent pinned-action runtime checks. CI
also builds Docker. Desktop workflows build on their target OS and smoke-test
serving `/registry` and quitting through `/shutdown`.

These are repository regression checks, not independent proof of realism,
throughput, operational interoperability, real-certificate signing, or every
feature inside a frozen app. Dependencies use version ranges without a lockfile
or SBOM. Action/base-image pins do not make desktop builds reproducible.

## Contributor map and next work

| Path | Role |
|---|---|
| `src/chaff/spec.py`, `engine.py` | Shared contract and execution path |
| `src/chaff/generators/`, `formats/`, `sinks/`, `updaters/` | Registered generation, encoding, delivery, and state-update plugins |
| `api/` | FastAPI service, browser UI, job lifecycle and access/egress/drafting controls |
| `examples/`, `tests/` | Runnable fixtures and regression checks |
| `packaging/`, `.github/workflows/` | Desktop launcher, installers, CI and release builds |
| `docs/adr/` | Decisions, proposed work, and scoped claims |

Read [AGENTS.md](AGENTS.md) for invariants and [ROADMAP.md](ROADMAP.md) for
status. Highest-value gaps include safe stream-secret handling and cancellation,
release/version alignment, stronger build/signing governance, scripted sensor
visibility, and the remaining case-management fixtures. Historian compression
has a design proposal. GRPC/protobuf and production-data masking remain out of scope.

## License

chaff is [MIT licensed](LICENSE). Desktop packages include
[THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt) and expose license routes.
Run `make notices` and `make license-check` in the packaging dependency
environment described in the [Makefile](Makefile) when updating bundled attribution.
