"""Planted rows, flags and the answer key (ADR-0050), plus the two time
generators an exercise needs to tell a story: `date_offset` and
`timestamp_hours`.

The contract these pin down:
- a spec without plants is byte-identical to before (INV-3);
- every plant lands exactly once, spread through its table, with its cells
  as written and everything else generated;
- the answer key names every flag's evidence as it appears in the output,
  and lives beside the data, never in it;
- a plant that can't land, or a flag nothing proves, fails at load.
"""

import io
import json
import zipfile
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from api.main import app
from chaff.engine import (
    answer_key,
    encode_flagged,
    encode_tables,
    generate_rows,
    generate_tables,
    iter_rows,
    run,
)
from chaff.spec import load_spec


def _people(**extra):
    spec = {
        "name": "people",
        "seed": 7,
        "rows": 200,
        "columns": [
            {"name": "id", "generator": "pattern", "params": {"pattern": "P-#####"}},
            {"name": "name", "generator": "full_name"},
            {"name": "city", "generator": "city"},
            {"name": "cast", "generator": "choice", "params": {"values": ["noise"]}, "hidden": True},
        ],
        "output": {"format": "csv"},
    }
    spec.update(extra)
    return spec


PLANTS = [
    {"cells": {"id": "P-90001", "city": "Farmhouse", "cast": "ring"}, "tags": ["F1"]},
    {"cells": {"id": "P-90002", "city": "Farmhouse", "cast": "ring"}, "tags": ["F1"]},
    {"cells": {"id": "P-90003", "city": "Lake House"}, "tags": ["D1"]},
]
FLAGS = [
    {"id": "F1", "title": "Two people registered at one farmhouse", "points": 2, "tier": 1},
    {"id": "D1", "title": "One person at a lake house", "kind": "decoy"},
]


# ── determinism and placement ────────────────────────────────────────

def test_a_spec_without_plants_is_byte_identical_to_before():
    """The plant machinery consumes no entropy when unused (INV-3)."""
    plain = load_spec(_people())
    empty = load_spec(_people(plants=[], flags=[]))
    assert generate_rows(plain) == generate_rows(empty)


def test_every_plant_lands_once_with_its_cells_as_written():
    spec = load_spec(_people(plants=PLANTS, flags=FLAGS))
    rows = generate_rows(spec)
    assert len(rows) == 200 + len(PLANTS)
    for plant in PLANTS:
        visible = {k: v for k, v in plant["cells"].items() if k != "cast"}
        hits = [r for r in rows if all(r[k] == v for k, v in visible.items())]
        assert len(hits) == 1, plant
        assert hits[0]["name"], "unplanted cells are still generated"
    assert all("cast" not in r for r in rows), "hidden columns stay hidden on planted rows"


def test_plants_are_spread_through_the_table_not_stacked_at_the_top():
    spec = load_spec(_people(plants=PLANTS, flags=FLAGS))
    key = answer_key(spec, {spec.name: generate_rows(spec)})
    positions = sorted(e["row"] for f in key["flags"] for e in f["evidence"])
    assert positions != [0, 1, 2]
    assert positions[-1] > 20


def test_plants_are_deterministic_under_the_seed():
    spec = load_spec(_people(plants=PLANTS, flags=FLAGS))
    assert generate_rows(spec) == generate_rows(spec)
    assert list(iter_rows(spec)) == generate_rows(spec)


# ── the answer key ───────────────────────────────────────────────────

def test_answer_key_lists_each_flags_evidence_as_output():
    spec = load_spec(_people(plants=PLANTS, flags=FLAGS))
    rows = generate_rows(spec)
    key = answer_key(spec, {spec.name: rows})
    assert key["flags_total"] == 1 and key["points_total"] == 2 and key["decoys_total"] == 1
    f1 = next(f for f in key["flags"] if f["id"] == "F1")
    assert {e["cells"]["id"] for e in f1["evidence"]} == {"P-90001", "P-90002"}
    for e in f1["evidence"]:
        assert rows[e["row"]] == e["cells"], "evidence row position points at the real row"
        assert "cast" not in e["cells"], "the key shows what players see, not hidden cells"


def test_file_run_writes_the_key_beside_the_data_never_in_it(tmp_path):
    spec = load_spec(_people(plants=PLANTS, flags=FLAGS,
                             sink={"sink": "file", "options": {"path": str(tmp_path / "people.csv")}}))
    receipt = run(spec)
    data = (tmp_path / "people.csv").read_text()
    key = json.loads((tmp_path / "people-answer-key.json").read_text())
    assert "answer key" in receipt
    assert "F1" not in data and "Two people" not in data
    assert key["flags"][0]["id"] == "F1"


def test_streaming_a_flagged_spec_is_refused_rather_than_losing_the_key():
    spec = load_spec(_people(plants=PLANTS, flags=FLAGS,
                             sink={"sink": "udp", "options": {"host": "127.0.0.1", "port": 9}}))
    with pytest.raises(ValueError, match="answer key"):
        run(spec)


def test_api_download_of_a_flagged_spec_is_a_zip_with_the_key():
    data = _people(plants=PLANTS, flags=FLAGS)
    r = TestClient(app).post("/generate", json=data)
    assert r.status_code == 200, r.text
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert names == ["people.csv", "people-answer-key.json"]
    assert [m[1] for m in encode_flagged(load_spec(data))] == names


# ── multi-table: plants that point at plants ─────────────────────────

def _ring():
    return {
        "name": "employees",
        "seed": 11,
        "rows": 50,
        "columns": [
            {"name": "emp_id", "generator": "pattern", "params": {"pattern": "E-####"}},
            {"name": "hired", "generator": "date_between",
             "params": {"start": "2025-01-01", "end": "2025-12-31"}},
            {"name": "cast", "generator": "choice", "params": {"values": ["noise"]}, "hidden": True},
        ],
        "plants": [
            {"cells": {"emp_id": "E-9001", "hired": "2025-06-02", "cast": "ring"}, "tags": ["F1"]},
        ],
        "tables": [{
            "name": "shipments",
            "rows": 80,
            "columns": [
                {"name": "emp_id", "generator": "fk",
                 "params": {"table": "employees", "column": "emp_id", "where": {"cast": "noise"}}},
                {"name": "hired", "generator": "parent", "params": {"via": "emp_id", "column": "hired"}},
                {"name": "shipped", "generator": "date_offset",
                 "params": {"base": "emp_id.hired", "min": 1, "max": 3}},
                {"name": "address", "generator": "street_address"},
            ],
            "plants": [
                {"cells": {"emp_id": "E-9001", "address": "1 Farm Rd"}, "tags": ["F1"]},
            ],
        }],
        "flags": [{"id": "F1", "title": "Ring hire's laptop to the farm"}],
        "output": {"format": "csv"},
    }


def test_a_planted_child_reads_through_its_planted_parent():
    """The fk `pin` hook: a planted fk value still feeds `parent` columns and
    dotted date bounds, as a drawn fk would."""
    tables = generate_tables(load_spec(_ring()))
    ship = next(r for r in tables["shipments"] if r["emp_id"] == "E-9001")
    assert ship["hired"] == "2025-06-02"
    assert "2025-06-03" <= ship["shipped"] <= "2025-06-05"
    assert ship["address"] == "1 Farm Rd"


def test_noise_rows_can_be_kept_off_the_cast():
    """A hidden marker + an fk `where` keeps random rows away from planted
    parents, so a finding isn't diluted by noise attached to the same person."""
    tables = generate_tables(load_spec(_ring()))
    assert sum(r["emp_id"] == "E-9001" for r in tables["shipments"]) == 1


def test_multitable_key_rides_with_the_tables():
    spec = load_spec(_ring())
    members = encode_tables(spec)
    assert [m[1] for m in members][-1] == "employees-answer-key.json"
    key = json.loads(members[-1][2])
    assert {e["table"] for e in key["flags"][0]["evidence"]} == {"employees", "shipments"}


def test_a_planted_fk_that_names_no_parent_fails_loudly():
    data = _ring()
    data["tables"][0]["plants"][0]["cells"]["emp_id"] = "E-NOPE"
    with pytest.raises(ValueError, match="matches no"):
        generate_tables(load_spec(data))


# ── load-time validation ─────────────────────────────────────────────

@pytest.mark.parametrize("change, message", [
    (lambda d: d["plants"][0]["cells"].update(nope=1), "no column for"),
    (lambda d: d["plants"][0]["tags"].append("F9"), "no flag has that id"),
    (lambda d: d["flags"].append({"id": "F2", "title": "unproved"}), "nothing could prove"),
    (lambda d: d["flags"].append({"id": "F1", "title": "again"}), "duplicate flag ids"),
])
def test_bad_plants_and_flags_fail_at_load(change, message):
    data = _people(plants=json.loads(json.dumps(PLANTS)), flags=json.loads(json.dumps(FLAGS)))
    change(data)
    with pytest.raises(ValueError, match=message):
        load_spec(data)


# ── date_offset ──────────────────────────────────────────────────────

def _one(columns, rows=300, seed=3):
    return generate_rows(load_spec({"name": "t", "seed": seed, "rows": rows,
                                    "columns": columns, "output": {"format": "csv"}}))


def test_date_offset_stays_in_bounds_and_keeps_the_shape():
    rows = _one([
        {"name": "d", "generator": "date_between", "params": {"start": "2025-01-28", "end": "2025-02-27"}},
        {"name": "later", "generator": "date_offset", "params": {"base": "d", "min": 2, "max": 5}},
        {"name": "t", "generator": "timestamp_between",
         "params": {"start": "2025-01-01T00:00:00", "end": "2025-01-02T00:00:00"}},
        {"name": "end", "generator": "date_offset",
         "params": {"base": "t", "min": 20, "max": 240, "unit": "minutes"}},
    ])
    for r in rows:
        gap = (date.fromisoformat(r["later"]) - date.fromisoformat(r["d"])).days
        assert 2 <= gap <= 5 and len(r["later"]) == 10
        mins = (datetime.fromisoformat(r["end"]) - datetime.fromisoformat(r["t"])).total_seconds() / 60
        assert 20 <= mins <= 240
    assert any(r["later"][8:] in ("29", "30", "31") for r in rows), "real calendar, not 28-day months"


def test_date_offset_of_a_null_base_is_null():
    rows = _one([
        {"name": "d", "generator": "date_between", "params": {"start": "2025-01-01", "end": "2025-02-01"},
         "null_rate": 1.0},
        {"name": "later", "generator": "date_offset", "params": {"base": "d", "min": 1, "max": 2}},
    ], rows=5)
    assert all(r["later"] is None for r in rows)


@pytest.mark.parametrize("params, message", [
    ({"min": 1, "max": 2}, "needs 'base'"),
    ({"base": "zzz", "min": 1, "max": 2}, "references 'zzz'"),
    ({"base": "d", "min": 5, "max": 2}, "'min' is above 'max'"),
])
def test_date_offset_bad_params_fail_at_load(params, message):
    with pytest.raises(ValueError, match=message):
        load_spec({"name": "t", "rows": 1, "output": {"format": "csv"}, "columns": [
            {"name": "d", "generator": "date_between"},
            {"name": "x", "generator": "date_offset", "params": params}]})


# ── timestamp_hours ──────────────────────────────────────────────────

def test_timestamp_hours_follows_the_hour_and_weekday_weights():
    night = [1 if h >= 19 or h < 4 else 0 for h in range(24)]
    rows = _one([{"name": "ts", "generator": "timestamp_hours", "params": {
        "start": "2025-07-01", "end": "2025-09-30", "hours": night, "weekdays": [1, 1, 1, 1, 1, 0, 0]}}],
        rows=2000)
    stamps = [datetime.fromisoformat(r["ts"]) for r in rows]
    assert all(s.hour >= 19 or s.hour < 4 for s in stamps)
    assert all(s.weekday() < 5 for s in stamps)
    assert min(stamps) >= datetime(2025, 7, 1) and max(stamps) <= datetime(2025, 9, 30, 23, 59, 59)
    assert stamps[-1].date() == datetime.fromisoformat(_one([{"name": "ts", "generator": "timestamp_hours", "params": {
        "start": "2025-07-01", "end": "2025-09-30", "hours": night, "weekdays": [1, 1, 1, 1, 1, 0, 0]}}],
        rows=2000)[-1]["ts"]).date(), "deterministic under the seed"


def test_timestamp_hours_rejects_malformed_weights():
    with pytest.raises(ValueError, match="24 weights"):
        _one([{"name": "ts", "generator": "timestamp_hours", "params": {"hours": [1, 2, 3]}}], rows=1)
    with pytest.raises(ValueError, match="7 weights"):
        _one([{"name": "ts", "generator": "timestamp_hours", "params": {"weekdays": [0] * 7}}], rows=1)


# ── per-table formats ────────────────────────────────────────────────

def test_each_table_can_arrive_in_its_own_format(tmp_path):
    """Source systems hand over different files (ADR-0050). The table's own
    `output` wins; tables without one use the spec's."""
    data = _ring()
    data["tables"][0]["output"] = {"format": "ndjson"}
    data["sink"] = {"sink": "file", "options": {"path": str(tmp_path / "x")}}
    spec = load_spec(data)
    assert [m[1] for m in encode_tables(spec)] == [
        "employees.csv", "shipments.ndjson", "employees-answer-key.json"]
    run(spec)
    first = (tmp_path / "shipments.ndjson").read_text().splitlines()[0]
    assert json.loads(first)["emp_id"]
    assert (tmp_path / "employees.csv").read_text().startswith("emp_id,hired")
    assert encode_tables(spec) == encode_tables(spec), "still byte-for-byte"


# ── crossing every parent with every value ───────────────────────────

def test_fk_each_times_and_choice_cycle_cross_parents_with_values():
    """Twelve paychecks per employee, one per payday, no duplicates."""
    tables = generate_tables(load_spec({
        "name": "emp", "seed": 1, "rows": 5, "output": {"format": "csv"},
        "columns": [{"name": "id", "generator": "row_id"}],
        "tables": [{"name": "pay", "rows": 15, "columns": [
            {"name": "id", "generator": "fk", "params": {"table": "emp", "column": "id", "each": True, "times": 3}},
            {"name": "day", "generator": "choice", "params": {"values": ["a", "b", "c"], "cycle": True}},
        ]}],
    }))
    pairs = [(r["id"], r["day"]) for r in tables["pay"]]
    assert len(set(pairs)) == 15
    assert pairs[:4] == [(1, "a"), (1, "b"), (1, "c"), (2, "a")]
