"""Small sqlite3-compatible adapter around Turso's remote libSQL driver.

main.py uses sqlite3-style named rows and IntegrityError handling. The libsql
package supports remote libSQL databases over HTTPS with DB-API queries but
returns plain tuples and raises ValueError for constraint failures, so this
adapter adds the small compatibility layer the application expects.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

try:
    import libsql
except ImportError:  # pragma: no cover - local SQLite does not need the driver
    libsql = None


class IntegrityError(Exception):
    """Raised for remote constraint failures, matching sqlite3.IntegrityError."""


def _raise_translated(error: Exception) -> None:
    message = str(error)
    lowered = message.lower()
    if "constraint failed" in lowered or "sqlite_constraint" in lowered:
        raise IntegrityError(message) from None
    raise error


class Row:
    """sqlite3.Row-like row supporting both name and positional access."""

    __slots__ = ("_keys", "_values", "_index")

    def __init__(self, keys: Sequence[str], values: Sequence[Any]) -> None:
        self._keys = tuple(keys)
        self._values = tuple(values)
        self._index = {name: index for index, name in enumerate(self._keys)}

    def keys(self) -> list[str]:
        return list(self._keys)

    def get(self, key: str, default: Any = None) -> Any:
        index = self._index.get(key)
        return self._values[index] if index is not None else default

    def __getitem__(self, key: str | int | slice) -> Any:
        if isinstance(key, str):
            return self._values[self._index[key]]
        return self._values[key]

    def __contains__(self, key: object) -> bool:
        return key in self._index

    def __iter__(self):
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return f"Row({dict(zip(self._keys, self._values))!r})"


class Cursor:
    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor
        description = getattr(cursor, "description", None) or ()
        self._keys = tuple(column[0] for column in description)

    def _row(self, values: Sequence[Any] | None) -> Row | None:
        if values is None:
            return None
        return Row(self._keys, values)

    @property
    def description(self) -> Any:
        return self._cursor.description

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def lastrowid(self) -> Any:
        return getattr(self._cursor, "lastrowid", None)

    def fetchone(self) -> Row | None:
        return self._row(self._cursor.fetchone())

    def fetchall(self) -> list[Row]:
        return [self._row(values) for values in self._cursor.fetchall()]

    def fetchmany(self, size: int | None = None) -> list[Row]:
        rows = self._cursor.fetchmany() if size is None else self._cursor.fetchmany(size)
        return [self._row(values) for values in rows]

    def __iter__(self):
        return self

    def __next__(self) -> Row:
        values = self._cursor.fetchone()
        if values is None:
            raise StopIteration
        return self._row(values)


class Connection:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def execute(self, sql: str, parameters: Sequence[Any] | Mapping[str, Any] | None = None) -> Cursor:
        try:
            raw = self._connection.execute(sql) if parameters is None else self._connection.execute(sql, parameters)
        except Exception as error:
            _raise_translated(error)
            raise AssertionError("unreachable")
        return Cursor(raw)

    def executemany(self, sql: str, parameters: Iterable[Sequence[Any] | Mapping[str, Any]]) -> Cursor:
        try:
            raw = self._connection.executemany(sql, parameters)
        except Exception as error:
            _raise_translated(error)
            raise AssertionError("unreachable")
        return Cursor(raw)

    def executescript(self, script: str) -> Cursor:
        try:
            raw = self._connection.executescript(script)
        except Exception as error:
            _raise_translated(error)
            raise AssertionError("unreachable")
        return Cursor(raw)

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "Connection":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        return False


def connect(url: str, auth_token: str | None = None) -> Connection:
    if libsql is None:
        raise RuntimeError("The libsql package is required when TURSO_DATABASE_URL is configured")
    return Connection(libsql.connect(url, auth_token=auth_token or ""))
