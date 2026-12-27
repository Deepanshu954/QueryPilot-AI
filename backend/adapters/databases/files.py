"""Asking your own spreadsheet: a CSV file becomes a small SQLite file, and from there on it is a database like any other.

The file is kept in the temporary folder of the server for a while. Its name is made of its content, so whoever
does not have the file cannot guess it. When it is gone, the page sends it again.
"""

import codecs
import contextlib
import csv
import functools
import hashlib
import io
import os
import re
import sqlite3
import tempfile
import unicodedata
from pathlib import Path
from typing import Callable, Optional

import pandas as pd
import sqlglot
from sqlalchemy.engine import URL

from ...core.data import SqlLanguage, Table
from ...core.ports import Database
from ...core.problems import DatabaseProblem, FileMissing
from .drivers import Sqlite

LARGEST_FILE = 4 * 1024 * 1024
MOST_COLUMNS = 200
NOT_A_TABLE = "This does not look like a CSV file. It needs one line of headings and at least one line of data."


# ============================================================
# Reading a CSV file, however it was made
# ============================================================


def read_csv(data: bytes) -> pd.DataFrame:
    """The file as a table with simple names, real numbers and dates that can be sorted. Raises DatabaseProblem."""
    text = _text(data)
    if not text.strip() or "\x00" in text[:10_000]:
        raise DatabaseProblem(NOT_A_TABLE)
    separator = _separator(text)
    try:
        raw = pd.read_csv(io.StringIO(text), sep=separator, header=None, dtype=str, keep_default_na=False, skipinitialspace=True, on_bad_lines="skip")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as error:
        raise DatabaseProblem(NOT_A_TABLE) from error

    has_headings = not any(_is_data(value) for value in raw.iloc[0])
    rows = raw.iloc[1:] if has_headings else raw
    if rows.empty:
        raise DatabaseProblem(NOT_A_TABLE)
    if raw.shape[1] > MOST_COLUMNS:
        raise DatabaseProblem(f"This file has more than {MOST_COLUMNS} columns.")
    names = _names(list(raw.iloc[0]) if has_headings else [""] * raw.shape[1])
    european = separator == ";"  # where a comma stands inside numbers, columns are separated by something else
    return pd.DataFrame({name: _convert(rows[i].str.strip(), european) for i, name in enumerate(names)}).reset_index(drop=True)


def _text(data: bytes) -> str:
    if data[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):  # the “Unicode text” of Excel
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _separator(text: str) -> str:
    try:
        return csv.Sniffer().sniff(text[:20_000], ",;\t|").delimiter
    except csv.Error:
        first = text.split("\n", 1)[0]
        return max(",;\t|", key=first.count)


def _is_data(value: str) -> bool:
    return bool(re.fullmatch(r"[-+]?[\d.,]*\d|\d{4}-\d{2}-\d{2}.*|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}", value.strip()))


def simple_name(text: str) -> str:
    """“Umsatz (€)” becomes umsatz: small letters, digits and underscores, which every query can use."""
    plain = unicodedata.normalize("NFKD", text.replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    name = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")
    return f"n{name}" if name[:1].isdigit() else name


@functools.lru_cache(maxsize=1000)
def _usable(name: str) -> str:
    """“order” means something in SQL, so it becomes order_. SQLite and the guard's parser know best which words do."""
    query = f"SELECT {name} FROM (SELECT 5 AS {name}) WHERE {name} > 1 GROUP BY {name}"
    try:
        is_column = [type(part) for part in sqlglot.parse_one(query, read="sqlite").selects] == [sqlglot.exp.Column]
        with contextlib.closing(sqlite3.connect(":memory:")) as connection:
            return name if is_column and connection.execute(query).fetchall() == [(5,)] else f"{name}_"
    except (sqlite3.Error, sqlglot.errors.SqlglotError):
        return f"{name}_"


def _names(headings: list[str]) -> list[str]:
    names: list[str] = []
    for i, heading in enumerate(headings, start=1):
        name = _usable(simple_name(heading) or f"column_{i}")
        count = 2
        unique = name
        while unique in names:
            unique, count = f"{name}_{count}", count + 1
        names.append(unique)
    return names


def _convert(column: pd.Series, european: bool) -> pd.Series:
    """Numbers and dates if every value is one. Otherwise the text stays as it is."""
    known = column[column != ""]
    if known.empty:
        return column.where(column != "", None)
    for attempt in (_as_numbers, _as_dates):
        converted = attempt(known, european)
        if converted is not None:
            return converted.reindex(column.index)
    return column.where(column != "", None)


def _as_numbers(known: pd.Series, european: bool) -> Optional[pd.Series]:
    if known.str.match(r"-?0\d").any():  # 01067 is a name made of digits
        return None
    plain = known.str.replace(r"^(-?)[$€£₹]\s?|\s?[$€£₹%]$", r"\1", regex=True)
    english = (r"-?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?", lambda s: s.str.replace(",", ""))
    continental = (r"-?(\d+|\d{1,3}(\.\d{3})+)(,\d+)?", lambda s: s.str.replace(".", "", regex=False).str.replace(",", "."))
    forms: tuple[tuple[str, Callable[[pd.Series], pd.Series]], ...] = (continental, english) if european else (english, continental)
    for pattern, clean in forms:
        if plain.str.fullmatch(pattern).all():
            numbers = pd.to_numeric(clean(plain))
            return numbers.astype("Int64") if (numbers % 1 == 0).all() and numbers.abs().max() < 2**63 else numbers.astype(float)
    return None


def _as_dates(known: pd.Series, european: bool) -> Optional[pd.Series]:
    if known.str.fullmatch(r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?Z?)?").all():
        times = pd.to_datetime(known, errors="coerce", format="mixed")
    elif known.str.fullmatch(r"\d{1,2}([/.-])\d{1,2}\1\d{4}").all():
        same = known.str.replace(r"[.-]", "/", regex=True)
        day_first, month_first = (pd.to_datetime(same, format=form, errors="coerce") for form in ("%d/%m/%Y", "%m/%d/%Y"))
        # 03/04/2026 can be read in two ways. A file is usually in order, so the reading that is in order wins.
        month_wins = day_first.isna().any() or (month_first.notna().all() and month_first.is_monotonic_increasing and not day_first.is_monotonic_increasing)
        times = month_first if month_wins else day_first
    else:
        return None
    if times.isna().any():
        return None
    times = times.dt.tz_localize(None) if times.dt.tz is not None else times
    days_only = (times == times.dt.normalize()).all()
    return times.dt.strftime("%Y-%m-%d" if days_only else "%Y-%m-%d %H:%M:%S")


# ============================================================
# Keeping it for a while
# ============================================================


class FileShelf:
    def __init__(self, most: int = 200, most_bytes: int = 300 * 1024 * 1024):
        self._most, self._most_bytes = most, most_bytes
        self._folder = Path(tempfile.gettempdir()) / "querypilot_files"

    def put(self, name: str, data: bytes) -> str:
        """Keeps the file and returns its address. Raises DatabaseProblem when it is not a table."""
        if len(data) > LARGEST_FILE:
            raise DatabaseProblem(f"This file is larger than {LARGEST_FILE // 1024 // 1024} MB.")
        table = _usable(simple_name(Path(name).stem)[:40] or "data")
        address = f"csv://{hashlib.sha256(data).hexdigest()}/{table}"
        path = self._place(address)
        if not path.exists():
            rows = read_csv(data)
            self._folder.mkdir(mode=0o700, exist_ok=True)
            handle, unfinished = tempfile.mkstemp(suffix=".db", dir=self._folder)
            os.close(handle)
            self._write(unfinished, table, rows)
            os.replace(unfinished, path)
            self._make_room()
        return address

    def path(self, address: str) -> str:
        """Where the file is. Raises FileMissing when this server does not have it."""
        path = self._place(address)
        if not path.exists():
            raise FileMissing("This file is not on the server any more. Please choose the file again.")
        os.utime(path)  # the ones that were not used for the longest time go first
        return str(path)

    def _place(self, address: str) -> Path:
        found = re.fullmatch(r"csv://([0-9a-f]{64})/([a-z0-9_]{1,41})", address)
        if not found:
            raise DatabaseProblem("This is not the address of a file.")
        return self._folder / f"{found[1]}-{found[2]}.db"

    @staticmethod
    def _write(path: str, table: str, rows: pd.DataFrame) -> None:
        def kind(column: pd.Series) -> str:
            if pd.api.types.is_integer_dtype(column):
                return "INTEGER"
            if pd.api.types.is_float_dtype(column):
                return "REAL"
            known = column.dropna().astype(str)
            if known.empty or not known.str.fullmatch(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?").all():
                return "TEXT"
            return "DATE" if known.str.len().max() == 10 else "TIMESTAMP"

        columns = ", ".join(f"{name} {kind(rows[name])}" for name in rows.columns)
        values = rows.astype(object).where(rows.notna(), None).itertuples(index=False, name=None)
        with contextlib.closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(f"CREATE TABLE {table} ({columns})")
            connection.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * rows.shape[1])})", values)

    def _make_room(self) -> None:
        """The newest files stay, up to a number and up to a size."""
        files = sorted(self._folder.glob("*-*.db"), key=lambda f: f.stat().st_mtime_ns, reverse=True)
        size = 0
        for position, file in enumerate(files):
            size += file.stat().st_size
            if position > 0 and (position >= self._most or size > self._most_bytes):
                file.unlink(missing_ok=True)

    def clear(self) -> None:
        for file in self._folder.glob("*.db"):
            file.unlink(missing_ok=True)


class CsvFile(Sqlite):
    """A file from the shelf. Everything else is what SQLite does anyway."""

    language = SqlLanguage("SQLite", "sqlite", Sqlite.language.hint)
    schemes = ("csv",)
    fields = ()  # there is no form for it: the page sends the file itself
    KIND = "CSV file"
    FEW = 12  # so many different words can be listed in a description

    def __init__(self, shelf: FileShelf):
        self._shelf = shelf

    def path(self, url: URL) -> str:
        return self._shelf.path(f"csv://{url.host}/{url.database}")

    def describe(self, database: Database, tables: dict[str, Table]) -> None:
        """Nobody has written descriptions for this file, so the AI gets the words that a column can contain."""
        for table in tables.values():
            for column in table.columns:
                if column.type == "TEXT":
                    words = database.run(f"SELECT DISTINCT {column.name} AS w FROM {table.name} WHERE {column.name} IS NOT NULL", self.FEW + 1, 5.0).rows["w"].astype(str).tolist()
                    if len(words) <= self.FEW and all(len(w) <= 40 for w in words):
                        column.about = f"one of: {', '.join(sorted(words))}"

