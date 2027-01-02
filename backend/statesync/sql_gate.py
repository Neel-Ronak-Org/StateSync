"""
The first of three checks a model-written query must pass before it reaches a database.

The SQL is parsed with PostgreSQL's own parser (pglast) and refused unless it is exactly one SELECT that reads
at least one of the workspace's tables and calls only functions listed here. The list is of what is allowed,
not of what is forbidden: PostgreSQL has hundreds of functions, and some run SQL held in a string
(query_to_xml), read files or sleep. A query refused for a function it does not need can be rewritten; a
forgotten entry in a list of forbidden ones would be a hole.

The other two checks do not depend on this one: the query runs in a READ ONLY transaction that is always
rolled back, through a login that may only SELECT.
"""

from __future__ import annotations

import pglast
from pglast import ast
from pglast.visitors import Visitor

MAX_SQL_CHARS = 8000

ALLOWED_FUNCTIONS = frozenset("""
    count sum avg min max stddev stddev_pop stddev_samp variance var_pop var_samp corr covar_pop covar_samp
    regr_slope regr_intercept regr_r2 percentile_cont percentile_disc mode array_agg string_agg bool_and bool_or
    every json_agg jsonb_agg json_object_agg jsonb_object_agg
    row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value
    abs ceil ceiling floor round trunc sign sqrt cbrt exp ln log log10 power pow mod div width_bucket
    lower upper initcap length char_length character_length octet_length substring substr left right btrim ltrim
    rtrim replace translate position strpos split_part concat concat_ws lpad rpad reverse overlay starts_with
    format regexp_replace regexp_match regexp_matches regexp_like regexp_count regexp_substr regexp_instr
    regexp_split_to_array regexp_split_to_table like_escape similar_to_escape md5 ascii chr unaccent similarity
    to_char to_number to_date to_timestamp
    date_trunc date_part extract date_bin age now make_date make_time make_timestamp make_timestamptz
    make_interval justify_days justify_hours justify_interval timezone isfinite overlaps
    generate_series unnest array_length array_position array_remove array_to_string string_to_array cardinality
    json_array_length jsonb_array_length json_array_elements jsonb_array_elements json_array_elements_text
    jsonb_array_elements_text json_each jsonb_each json_each_text jsonb_each_text json_object_keys
    jsonb_object_keys json_extract_path jsonb_extract_path json_extract_path_text jsonb_extract_path_text
    json_build_object jsonb_build_object to_json to_jsonb
    date time timestamp timestamptz interval text varchar numeric int4 int8 float8 bool
    st_area st_astext st_centroid st_contains st_distance st_dwithin st_intersects st_length st_makepoint
    st_setsrid st_within st_x st_y
""".split())


class _Reader(Visitor):
    """Collects what the whole statement does, at any depth."""

    def __init__(self) -> None:
        self.tables: list[tuple[str | None, str]] = []
        self.ctes: set[str] = set()
        self.functions: set[str] = set()
        self.problem: str | None = None

    def visit(self, ancestors, node) -> None:
        if isinstance(node, (ast.InsertStmt, ast.UpdateStmt, ast.DeleteStmt, ast.MergeStmt)):
            self.problem = "the query may not change data"
        elif isinstance(node, ast.IntoClause):
            self.problem = "SELECT INTO creates a table"
        elif isinstance(node, ast.LockingClause):
            self.problem = "the query may not lock rows"
        elif isinstance(node, ast.FuncCall):
            name = ".".join(part.sval.lower() for part in node.funcname)
            self.functions.add(name.removeprefix("pg_catalog."))   # EXTRACT parses as pg_catalog.extract
        elif isinstance(node, ast.RangeVar):
            self.tables.append((node.schemaname, node.relname))
        elif isinstance(node, ast.CommonTableExpr):
            self.ctes.add(node.ctename)


def _is_system(schema: str | None, table: str) -> bool:
    return (schema or "").lower() in ("pg_catalog", "information_schema") or table.lower().startswith("pg_")


def refusal(sql: str, schema_name: str) -> str | None:
    """Why this SQL may not run, in words the model can act on, or None when it may. `schema_name` is the one schema
    the workspace reads."""
    if len(sql) > MAX_SQL_CHARS:
        return f"the SQL is longer than {MAX_SQL_CHARS} characters"
    try:
        statements = pglast.parse_sql(sql)
    except pglast.Error as exc:
        return f"the SQL does not parse: {exc}"
    if len(statements) != 1:
        return f"expected exactly one statement, got {len(statements)}"
    if not isinstance(statements[0].stmt, ast.SelectStmt):
        return "only a SELECT may run"

    reader = _Reader()
    reader(statements[0])
    if reader.problem:
        return reader.problem
    tables = [(schema, table) for schema, table in reader.tables if schema or table not in reader.ctes]
    if not tables:
        return "the query reads no table, so it cannot answer from the data"
    system = [table for schema, table in tables if _is_system(schema, table)]
    if system:
        return f"{system[0]} is a system table, not the workspace's data"
    outside = [f"{schema}.{table}" for schema, table in tables if schema and schema != schema_name]
    if outside:
        return f"{outside[0]} is outside this workspace's tables"
    unknown = sorted(reader.functions - ALLOWED_FUNCTIONS)
    if unknown:
        return f"the function {unknown[0]} is not allowed"
    return None
