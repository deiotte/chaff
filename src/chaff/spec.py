"""chaff spec contract.

The spec IS the product. The UI builds specs, the CLI consumes specs,
the API transports specs. The engine only ever sees a validated DatasetSpec.

Design rules (see docs/adr/0001, 0002, 0003):
- Columns declare a *semantic generator*, not a physical type. Physical
  types are the format encoder's problem.
- `format` (how bytes are encoded) and `sink` (where bytes go) are
  independent axes. Any format may pair with any compatible sink.
- `seed` makes generation deterministic: same spec + same seed = same bytes.
"""

from __future__ import annotations

import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

SPEC_VERSION = "1.0"


# Dataset and table names become *filenames*: one file per table on disk, one
# member per table in the downloaded zip. Unvalidated, `../escaped` wrote
# outside the requested output directory (CLI) and produced a traversal entry
# in the archive (API). Gate it here, at the contract, so every interface —
# CLI, API, UI, anything later — inherits the same rule (INV-1).
_PATH_HOSTILE = re.compile(r"[\x00-\x1f\x7f/\\]")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")
# Windows refuses these as filenames regardless of extension.
_WINDOWS_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


def _reject_unsafe_name(value: str, what: str) -> str:
    """Reject a name that can't be used as a single, safe path component.

    Deliberately permissive about ordinary text — spaces, dots and unicode are
    fine, because office Joe names a dataset "Q3 sales" — and strict about the
    things that make a name stop being one path component.
    """
    if _PATH_HOSTILE.search(value):
        raise ValueError(
            f"{what} '{value}' may not contain path separators or control characters "
            "(it becomes a filename)")
    stripped = value.strip()
    if stripped in (".", "..") or set(stripped) == {"."}:
        raise ValueError(f"{what} '{value}' is not a usable filename")
    if _WINDOWS_DRIVE.match(value):
        raise ValueError(f"{what} '{value}' may not start with a drive letter")
    if stripped.split(".")[0].lower() in _WINDOWS_RESERVED:
        raise ValueError(f"{what} '{value}' is a reserved device name on Windows")
    if value != stripped:
        raise ValueError(f"{what} '{value}' has leading or trailing whitespace")
    return value


def _reject_duplicate_columns(cols: list["ColumnSpec"]) -> list["ColumnSpec"]:
    names = [c.name for c in cols]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ValueError(f"duplicate column names: {sorted(dupes)}")
    return cols


class ColumnSpec(BaseModel):
    """One column: a name, a semantic generator, and its parameters."""

    name: str = Field(..., min_length=1, description="Column/field name in the output.")
    generator: str = Field(..., description="Registered generator id, e.g. 'full_name', 'choice_weighted'.")
    params: dict[str, Any] = Field(default_factory=dict, description="Generator-specific parameters.")
    null_rate: float = Field(0.0, ge=0.0, le=1.0, description="Probability [0,1] a value is null/empty.")
    hidden: bool = Field(False, description=(
        "Generate this column but leave it out of the output. Later columns, "
        "`derived` formulas and child tables' `parent` columns can still read "
        "it (ADR-0044) — e.g. the clean value a dirty column is made from."))

    @field_validator("name")
    @classmethod
    def name_is_identifier_friendly(cls, v: str) -> str:
        # Permissive on purpose (office Joe types spaces); encoders quote as needed.
        if v.strip() != v or not v:
            raise ValueError("column name must be non-empty with no leading/trailing whitespace")
        return v


class OutputSpec(BaseModel):
    """Format axis: how the rows are encoded."""

    format: str = Field(..., description="Registered format id: csv, tsv, json, ndjson, sql, ...")
    options: dict[str, Any] = Field(default_factory=dict, description="Format-specific options (e.g. sql dialect).")


class SinkSpec(BaseModel):
    """Sink axis: where the encoded bytes terminate."""

    sink: str = Field("file", description="Registered sink id: file, http, kafka, tcp, udp, ...")
    options: dict[str, Any] = Field(default_factory=dict, description="Sink-specific options (path, url, topic, rate...).")


class PlantSpec(BaseModel):
    """One hand-written row placed among the generated ones (ADR-0050).

    Generated rows are a haystack; a plant is a needle someone put there on
    purpose — the laptop shipped to the wrong house, the account four people
    are paid into. `cells` fixes the values that make the row a finding;
    every column it doesn't name is generated as usual, so a planted row
    looks like its neighbours everywhere except where it matters.

    `tags` name the `flags` this row is evidence for. The answer key lists
    every tagged row under its flag, so the finding is decided before the
    data exists instead of discovered in it afterwards.
    """

    cells: dict[str, Any] = Field(..., min_length=1, description=(
        "Literal values for this row, by column name. Unnamed columns are generated."))
    tags: list[str] = Field(default_factory=list, description=(
        "Ids of the `flags` this row is evidence for (answer key)."))


class FlagSpec(BaseModel):
    """One planted finding — or one decoy — in an analytical exercise (ADR-0050).

    A flag is what a player is scored for finding. A decoy is a pattern that
    looks like a finding and isn't; naming it is a false accusation. Both are
    proved by the planted rows tagged with their id, and both go into the
    answer key written beside the data, never into it.
    """

    id: str = Field(..., min_length=1, description="Short id plants tag, e.g. 'F1' or 'D3'.")
    title: str = Field(..., min_length=1, description="One line: what the finding is.")
    kind: Literal["flag", "decoy"] = Field("flag", description="'flag' scores; 'decoy' costs.")
    points: float = Field(1.0, ge=0, description="Points for finding it (or lost for accusing a decoy).")
    tier: Optional[int] = Field(None, ge=1, description="Difficulty tier, if the exercise uses tiers.")
    description: Optional[str] = Field(None, description="How the finding hides and what proves it.")


class TableSpec(BaseModel):
    """One additional related table in a multi-table spec (Phase 3, ADR-0008).

    Same generation unit as the top-level table — a name, a row count, and
    columns — but no output/sink of its own: format and delivery are shared
    across all tables in the spec. Use the `fk` generator in a column to
    reference another table's column for foreign-key integrity.
    """

    name: str = Field(..., min_length=1, description="Table name; used for its filename and SQL table name.")
    rows: int = Field(..., ge=1, le=10_000_000, description="Record count for this table.")
    columns: list[ColumnSpec] = Field(..., min_length=1)
    plants: list[PlantSpec] = Field(default_factory=list, description=(
        "Hand-written rows mixed in among the generated ones (ADR-0050)."))
    output: Optional[OutputSpec] = Field(None, description=(
        "Encode this table as this format instead of the spec's `output` (ADR-0050). "
        "Different source systems hand over different files: HR as Excel, VPN logs as "
        "NDJSON, a carrier's manifest as XML."))

    @field_validator("name")
    @classmethod
    def _name_is_a_safe_filename(cls, v: str) -> str:
        return _reject_unsafe_name(v, "table name")

    @field_validator("columns")
    @classmethod
    def _cols_unique(cls, v: list[ColumnSpec]) -> list[ColumnSpec]:
        return _reject_duplicate_columns(v)


class UpdateSpec(BaseModel):
    """One per-tick update rule applied to an entity's state (ADR-0009)."""

    updater: str = Field(..., description="Registered updater id: movement, lifecycle, drift, ...")
    params: dict[str, Any] = Field(default_factory=dict, description="Updater-specific parameters.")


class ObserverSpec(BaseModel):
    """One viewpoint onto an entity scene (ADR-0033).

    An entity scene is ground truth: where each thing actually was, tick by
    tick. An observer is a **sensor's account of it** — the same scene, seen
    imperfectly, under identifiers of its own choosing.

    Two observers over one scene produce what a cross-source consumer needs
    and a single feed can never supply: two independent reports of the same
    real-world object, arriving under different ids, in slightly different
    places. Whether that consumer can tell they are one thing is the question
    the pair exists to ask; if they shared an id there would be nothing to ask.

    Each observer renders every `(entity, tick)` snapshot into its own output
    file. Format and sink stay shared, so this is a property of the scene and
    not a third axis (INV-2).
    """

    name: str = Field(..., min_length=1, description="Observer id; also its output filename.")
    id_pattern: Optional[str] = Field(
        None,
        description="Pattern for this observer's entity ids (see the `pattern` generator). "
                    "Omit to reuse the scene's own ids — which makes the observers agree on "
                    "identity, and is usually not what you want.",
    )
    position_error_m: float = Field(
        0.0, ge=0.0, le=100_000.0,
        description="How far this observer may misplace a thing, in metres. Bounded, not Gaussian: "
                    "every report lands within this radius of the truth, so a fixture's expectations "
                    "are exact rather than probabilistic.",
    )
    lat_column: str = Field("lat", description="Column carrying latitude, perturbed by position_error_m.")
    lon_column: str = Field("lon", description="Column carrying longitude, perturbed by position_error_m.")
    reports: dict[str, Any] = Field(
        default_factory=dict,
        description="Constant columns this observer adds to every row — what the sensor says "
                    "about itself rather than about the scene. A unit that knows its horizontal "
                    "error is six metres reports `{\"ce\": 6.0}`, and two observers with "
                    "different error radii then disagree honestly instead of both claiming "
                    "the same accuracy.",
    )
    misreports: dict[str, float] = Field(
        default_factory=dict,
        description="Numeric columns this observer scales by a factor before reporting them — "
                    "`{\"speed\": 1.9438}` is a sensor measuring metres per second and putting "
                    "knots on the wire while still calling them metres per second. Deliberately a "
                    "FAULT and named as one: every value stays finite, in range and plausible, so "
                    "nothing downstream refuses it and no amount of reading the feed reveals it. "
                    "Position has its own channel in `position_error_m`; this is for everything "
                    "else a sensor can be confidently wrong about.",
    )
    clock_error_s: float = Field(
        0.0,
        description="Seconds this observer's clock is wrong by, BEYOND any offset it declares. "
                    "A `base_time` override in `options` is a declared offset — legitimate scene "
                    "design, and recorded in the answer key so a consumer can be held to it. This "
                    "is the undeclared remainder: a clock nobody knows is wrong. Deliberately a "
                    "FAULT, like `misreports` and `frame_center_error_m`. It shifts every "
                    "timestamp equally, so ordering and intervals both survive it and only a "
                    "comparison against the truth can see it.",
    )
    format: Optional[str] = Field(
        None,
        description="Encode this observer's feed as this format instead of `output.format`. "
                    "Two sensors watching one scene need not speak the same language, and a "
                    "consumer that fuses across them is exactly the one worth rehearsing "
                    "against — so a scene can render one observer as CoT and another as VMTI. "
                    "Format and sink stay independent axes (INV-2); the observer only picks "
                    "which encoder its own rendering goes through.",
    )
    options: dict[str, Any] = Field(
        default_factory=dict,
        description="Format options overlaid on `output.options` for this observer's file only. "
                    "Where a per-observer difference is a property of the encoding rather than of "
                    "the scene — a clock offset via `base_time`, a different reported type — it "
                    "belongs here, so the observer stays format-agnostic.",
    )

    @field_validator("name")
    @classmethod
    def _name_is_a_safe_filename(cls, v: str) -> str:
        return _reject_unsafe_name(v, "observer name")


class EntitySpec(BaseModel):
    """Stateful entities that evolve over time (Phase 3, ADR-0009).

    When present, the engine stops generating independent rows and instead
    creates `count` entities, each with initial state from the spec's
    `columns`, then advances them `ticks` times applying `updates`. Output
    is one snapshot row per (tick, entity): `entities × ticks` rows, time
    ordered. The top-level `rows` is ignored in this mode.
    """

    count: int = Field(..., ge=1, le=1_000_000, description="Number of entities.")
    ticks: int = Field(..., ge=1, le=1_000_000, description="Snapshots per entity (time steps).")
    id_column: str = Field("entity_id", description="Output column carrying the entity id.")
    id_pattern: Optional[str] = Field(
        None, description="Pattern for entity ids (see the `pattern` generator); default is sequential ints."
    )
    tick_column: str = Field("tick", description="Output column carrying the 0-based tick number.")
    updates: list[UpdateSpec] = Field(default_factory=list, description="Per-tick update rules, applied in order.")
    observers: list[ObserverSpec] = Field(
        default_factory=list,
        description="Viewpoints onto this scene (ADR-0033). Empty = one feed of the truth itself; "
                    "two or more = one file per observer, each an imperfect account of the same "
                    "entities. Adding observers never changes the underlying scene.",
    )

    @model_validator(mode="after")
    def _observer_names_unique(self) -> "EntitySpec":
        names = [o.name for o in self.observers]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"duplicate observer names: {sorted(dupes)}")
        return self


class DatasetSpec(BaseModel):
    """The whole contract. Serialize to JSON, save it, share it, version it."""

    spec_version: str = Field(SPEC_VERSION, description="Contract version for forward migration.")
    name: str = Field(..., min_length=1, description="Dataset/table name; used by SQL encoder and filenames.")
    description: Optional[str] = Field(None, description="Human context; shown in the preset library UI.")
    seed: Optional[int] = Field(None, description="RNG seed. Set it and the dataset is reproducible byte-for-byte.")
    rows: Optional[int] = Field(None, ge=1, le=10_000_000, description="Record count. Not used when `entity` is set.")
    columns: list[ColumnSpec] = Field(..., min_length=1)
    output: OutputSpec
    sink: SinkSpec = Field(default_factory=SinkSpec)

    # Additional related tables (Phase 3, ADR-0008). The top-level name/
    # columns/rows are the primary table; `tables` holds the rest. Absent =>
    # a single-table spec, byte-for-byte identical to before.
    tables: Optional[list[TableSpec]] = Field(
        None, description="Additional related tables; use `fk` columns for referential integrity."
    )

    # Stateful entities that evolve over time (Phase 3, ADR-0009). Presence
    # switches the engine from independent-row generation to per-entity
    # update loops (tracks, lifecycles, sensors). Absent => unchanged.
    entity: Optional[EntitySpec] = Field(None, description="Stateful entity config (ADR-0009).")

    # Planted rows and the findings they prove (ADR-0050). Empty => the
    # spec generates exactly what it did before, byte for byte.
    plants: list[PlantSpec] = Field(default_factory=list, description=(
        "Hand-written rows mixed in among the primary table's generated ones (ADR-0050)."))
    flags: list[FlagSpec] = Field(default_factory=list, description=(
        "Findings (and decoys) proved by tagged plants; written to an answer key beside the data."))

    @field_validator("name")
    @classmethod
    def _name_is_a_safe_filename(cls, v: str) -> str:
        return _reject_unsafe_name(v, "dataset name")

    @field_validator("columns")
    @classmethod
    def column_names_unique(cls, v: list[ColumnSpec]) -> list[ColumnSpec]:
        return _reject_duplicate_columns(v)

    @model_validator(mode="after")
    def _rows_required_without_entity(self) -> "DatasetSpec":
        # `rows` drives independent-row generation; entity specs derive their
        # length from count × ticks instead, so rows is optional there.
        if self.entity is None and self.rows is None:
            raise ValueError("rows is required (except for entity specs, which use count × ticks)")
        return self

    @model_validator(mode="after")
    def _entity_and_tables_are_exclusive(self) -> "DatasetSpec":
        """`entity` and `tables` describe incompatible generation modes.

        The engine takes the multi-table path first and never looks at
        `entity`, so a spec carrying both silently loses the entity config —
        and with `rows` omitted (legal for an entity spec) the table path has
        no row count and crashes deep in generation. Reject the combination
        here so the CLI, API and UI all get one clear error at load time.
        """
        if self.entity and self.tables:
            raise ValueError(
                "a spec cannot set both `entity` and `tables`: stateful entities "
                "and multi-table generation are different modes. Use one or the other."
            )
        return self

    @model_validator(mode="after")
    def _table_names_unique(self) -> "DatasetSpec":
        if self.tables:
            names = [self.name] + [t.name for t in self.tables]
            dupes = {n for n in names if names.count(n) > 1}
            if dupes:
                raise ValueError(f"duplicate table names: {sorted(dupes)}")
        return self

    @model_validator(mode="after")
    def _validate_derived_formulas(self) -> "DatasetSpec":
        """Fail early (at load) if a `derived` column's formula is malformed
        or references a column that isn't declared before it — so the UI/CLI
        shows a precise error instead of a surprise at generation time. The
        evaluator import is lazy to keep the spec module free of engine deps."""
        from .generators._expr import FormulaError, validate_expr

        def check(cols: list[ColumnSpec], where: str) -> None:
            seen: set[str] = set()
            for c in cols:
                if c.generator == "derived":
                    expr = c.params.get("expr") or c.params.get("formula")
                    if not expr:
                        raise ValueError(f"{where} column '{c.name}': derived needs an 'expr'")
                    try:
                        refs = validate_expr(expr)
                    except FormulaError as e:
                        raise ValueError(f"{where} column '{c.name}': {e}") from None
                    missing = refs - seen
                    if missing:
                        raise ValueError(
                            f"{where} column '{c.name}' formula references {sorted(missing)}, "
                            "which must be column(s) declared before it")
                seen.add(c.name)

        check(self.columns, "dataset")
        for t in self.tables or []:
            check(t.columns, f"table '{t.name}'")
        return self

    @model_validator(mode="after")
    def _validate_geo_links(self) -> "DatasetSpec":
        """Fail early if a column's {'from': X} doesn't point at a linked
        `country` column declared before it (ADR-0015) — a precise error
        instead of a silent independent fallback at generation time."""
        linkable = {"city", "timezone", "lat", "lon", "currency_code"}

        def check(cols: list[ColumnSpec], where: str) -> None:
            declared: set[str] = set()
            anchors: set[str] = set()  # names of linked `country` columns seen so far
            for c in cols:
                src = c.params.get("from")
                if src is not None:
                    if c.generator not in linkable:
                        raise ValueError(
                            f"{where} column '{c.name}': 'from' is only valid on "
                            f"{sorted(linkable)}, not '{c.generator}'")
                    if src not in declared:
                        raise ValueError(
                            f"{where} column '{c.name}': 'from' references '{src}', "
                            "which must be a column declared before it")
                    if src not in anchors:
                        raise ValueError(
                            f"{where} column '{c.name}': 'from' references '{src}', which "
                            "must be a `country` column with {\"link\": true}")
                declared.add(c.name)
                if c.generator == "country" and c.params.get("link"):
                    anchors.add(c.name)

        check(self.columns, "dataset")
        for t in self.tables or []:
            check(t.columns, f"table '{t.name}'")
        return self

    @model_validator(mode="after")
    def _validate_parent_links(self) -> "DatasetSpec":
        """Fail early on a broken correlated-FK reference (ADR-0043): a
        `parent` column whose `via` isn't an fk declared before it, or names a
        column its parent table doesn't have; an fk `where`/`match` naming a
        parent column that doesn't exist, or a `match` on a cell not yet
        generated; a date `after`/`before` pointing at a later column."""
        tables = {self.name: self.columns}
        for t in self.tables or []:
            tables[t.name] = t.columns
        names = {t: {c.name for c in cols} for t, cols in tables.items()}

        def parent_cols(where: str, c: ColumnSpec, table: Any) -> set[str]:
            if table not in names:
                raise ValueError(f"{where} column '{c.name}': fk table '{table}' doesn't exist")
            return names[table]

        for tname, cols in tables.items():
            where = "dataset" if tname == self.name else f"table '{tname}'"
            declared: set[str] = set()
            fks: dict[str, Any] = {}  # fk column -> parent table name
            for c in cols:
                p = c.params
                if c.generator == "fk" and (p.get("where") or p.get("match")):
                    known = parent_cols(where, c, p.get("table"))
                    for k in list(p.get("where") or {}) + list(p.get("match") or {}):
                        if k not in known:
                            raise ValueError(
                                f"{where} column '{c.name}': fk filter names '{k}', "
                                f"which table '{p.get('table')}' doesn't have")
                    for k, v in (p.get("where") or {}).items():
                        if not isinstance(v, (str, int, float, bool)) and v is not None:
                            raise ValueError(
                                f"{where} column '{c.name}': fk where '{k}' must be a single "
                                f"value (text, number, true/false or null), not {v!r}")
                    for k, own in (p.get("match") or {}).items():
                        if own not in declared:
                            raise ValueError(
                                f"{where} column '{c.name}': match '{k}' reads '{own}', "
                                "which must be a column declared before it")
                if c.generator == "parent":
                    via, col = p.get("via"), p.get("column")
                    if via not in fks:
                        raise ValueError(
                            f"{where} column '{c.name}': parent 'via' must name an fk "
                            f"column declared before it, not {via!r}")
                    if col not in names[fks[via]]:
                        raise ValueError(
                            f"{where} column '{c.name}': table '{fks[via]}' has no column {col!r}")
                if c.generator == "date_offset" and p.get("base") is None:
                    raise ValueError(
                        f"{where} column '{c.name}': date_offset needs 'base' naming the "
                        "column it counts from")
                if c.generator == "date_offset" and float(p.get("min", 0)) > float(p.get("max", 0)):
                    raise ValueError(f"{where} column '{c.name}': date_offset 'min' is above 'max'")
                if c.generator in ("date_between", "timestamp_between", "timestamp_hours",
                                   "date_offset"):
                    for key in ("after", "before", "base"):
                        ref = p.get(key)
                        if ref is None or ref in declared:
                            continue
                        via, dot, col = str(ref).partition(".")
                        if not (dot and via in fks and col in names[fks[via]]):
                            raise ValueError(
                                f"{where} column '{c.name}': '{key}' references {ref!r}, "
                                "which must be a column declared before it, or "
                                "'<fk column>.<parent column>'")
                if c.generator == "fk" and p.get("each") and (p.get("where") or p.get("match")):
                    raise ValueError(
                        f"{where} column '{c.name}': fk 'each' walks every parent in order, "
                        "so it can't also filter with 'where' or 'match'")
                if c.generator in ("dirty", "legacy_date") and p.get("source") not in declared:
                    raise ValueError(
                        f"{where} column '{c.name}': '{c.generator}' needs 'source' naming a "
                        f"column declared before it, not {p.get('source')!r}")
                if c.generator == "first_name" and "sex_from" in p and p["sex_from"] not in declared:
                    raise ValueError(
                        f"{where} column '{c.name}': 'sex_from' references "
                        f"{p['sex_from']!r}, which must be a column declared before it")
                if c.generator == "fk":
                    fks[c.name] = p.get("table")
                declared.add(c.name)
        return self


    @model_validator(mode="after")
    def _validate_plants_and_flags(self) -> "DatasetSpec":
        """Fail at load on a plant that can't land or a flag nothing proves
        (ADR-0050): a cell naming a column the table doesn't have, a tag
        naming no flag, a flag no plant is tagged with (unscoreable), a
        duplicate flag id, or plants on an entity spec (no fixed rows)."""
        tables = [(self.name, "dataset", self.columns, self.plants)]
        for t in self.tables or []:
            tables.append((t.name, f"table '{t.name}'", t.columns, t.plants))
        if self.entity and self.plants:
            raise ValueError("plants need fixed rows; an entity spec's rows are ticks, not rows")
        ids = [f.id for f in self.flags]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate flag ids: {sorted(dupes)}")
        tagged: set[str] = set()
        for _, where, cols, plants in tables:
            known = {c.name for c in cols}
            for n, plant in enumerate(plants, 1):
                unknown = set(plant.cells) - known
                if unknown:
                    raise ValueError(
                        f"{where} plant #{n} sets {sorted(unknown)}, which the table has no column for")
                missing = set(plant.tags) - set(ids)
                if missing:
                    raise ValueError(
                        f"{where} plant #{n} is tagged {sorted(missing)}, but no flag has that id")
                tagged.update(plant.tags)
        unproved = [i for i in ids if i not in tagged]
        if unproved:
            raise ValueError(
                f"flags {unproved} have no planted row tagged with them, so nothing could prove them")
        return self


def load_spec(data: dict[str, Any] | str) -> DatasetSpec:
    """Parse and validate a spec from a dict or JSON string."""
    if isinstance(data, str):
        return DatasetSpec.model_validate_json(data)
    return DatasetSpec.model_validate(data)
