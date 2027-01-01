"""
Why a query failed, decided by fixed rules and not by a model: a category, and the hint the SQL writer gets on
its next attempt.
"""

from __future__ import annotations

from statesync.company_db import QueryFailed
from statesync.pipeline.state import Failure

# By PostgreSQL's error code.
_BY_SQLSTATE = {
    "42601": ("syntax", "The statement does not parse. Write valid PostgreSQL without changing what it asks."),
    "42703": ("unknown_column", "That column does not exist. Look at the foreign keys for the table that has it."),
    "42P01": ("unknown_table", "That table does not exist. Use only the tables in the schema."),
    "42702": ("ambiguous_column", "A column name is in more than one table. Put the table alias before every column."),
    "42883": ("type_mismatch", "No such operator for these types. Check how the values are stored before casting."),
    "22007": ("type_mismatch", "A date is not written the way its column expects. Check it against the sampled rows."),
    "22P02": ("type_mismatch", "A value has the wrong format for its type. Check it against the sampled rows."),
    "42803": ("aggregation", "A selected column is neither grouped nor aggregated. Aggregate it or group by it."),
    "57014": ("timeout", "The query took too long. Read fewer rows: add a filter."),
    "42501": ("permission_denied", ""),
}
# By the start of the SQL gate's reason (sql_gate.py), when the query never reached the database.
_BY_REASON = {
    "the query reads no table": ("no_data_source", ""),
    "the SQL does not parse": _BY_SQLSTATE["42601"],
    "the function": ("function_not_allowed", "Write the query without that function, using ordinary aggregate, text, "
                                             "number and date functions."),
}
_EMPTY = ("empty_result", "The query ran but no rows matched. Check the filter values against the sampled rows.")
_OTHER = ("other", "Read the message and fix what it names.")

# Trying again cannot help: the database does not hold the data, or the request itself is not allowed.
FINAL = frozenset({"no_data_source", "permission_denied"})


def explain(sql: str, error: QueryFailed) -> Failure:
    if error.sqlstate:
        category, hint = _BY_SQLSTATE.get(error.sqlstate, _OTHER)
    else:
        reason = error.message.removeprefix("Rejected: ")
        category, hint = next((found for start, found in _BY_REASON.items() if reason.startswith(start)),
                              ("permission_denied", ""))
    return Failure(sql, category, error.message, hint, error.sqlstate)


def empty(sql: str) -> Failure:
    return Failure(sql, _EMPTY[0], "The query ran but returned no rows.", _EMPTY[1])
