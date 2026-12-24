"""Opens any kind of database by its address."""

import re
from typing import Mapping, Sequence
from urllib.parse import unquote

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from ...core.data import DataSource
from ...core.problems import DatabaseProblem
from .database import SqlAlchemyDatabase, hide_passwords
from .drivers import BigQuery, Driver, MySql, PostgreSql, Snowflake, Sqlite, SqlServer

__all__ = ["Connector", "hide_passwords"]


class Connector:
    """Knows the drivers, and nothing about what is special in them."""

    STANDARD: Sequence[Driver] = (PostgreSql(), MySql(), Sqlite(), SqlServer(), Snowflake(), BigQuery())

    def __init__(self, drivers: Sequence[Driver] = STANDARD):
        self._drivers = drivers

    def kinds(self) -> list[dict]:
        """What the page has to know to offer every kind of database."""
        return [{"kind": d.language.title, "fields": list(d.fields), "port": d.port, "example": d.example, "needs": d.package} for d in self._drivers if d.fields]

    def address(self, kind: str, fields: Mapping[str, str]) -> str:
        """The address made of the single fields of a form."""
        driver = next((d for d in self._drivers if kind.lower() in (d.language.title.lower(), *d.schemes)), None)
        if driver is None:
            raise DatabaseProblem(f"“{kind}” is not a supported kind of database.")
        return driver.url(fields).render_as_string(hide_password=False)

    def parse(self, address: str) -> tuple[Driver, URL]:
        """Turns an address into its parts. A password may contain any character, encoded or not."""
        address = address.strip()
        if "://" not in address:
            raise DatabaseProblem("This is not a database address. It should look like postgresql://user:password@host:5432/name.")
        written = address.split("://", 1)[0].lower()
        scheme = written.split("+")[0]
        driver = next((d for d in self._drivers if scheme in d.schemes), None)
        if driver is None:
            raise DatabaseProblem(f"“{scheme}” is not a supported kind of database.")

        with_password = re.fullmatch(r"([^:/]+)://([^:/@]*):(.*)@([^@]*)", address, re.DOTALL)
        try:
            if with_password:
                _, user, password, rest = with_password.groups()
                encoded = re.search(r"%[0-9A-Fa-f]{2}", password)
                url = make_url(f"{scheme}://{rest}").set(username=unquote(user), password=unquote(password) if encoded else password)
            else:
                url = make_url(address)
        except (SQLAlchemyError, ValueError) as error:
            raise DatabaseProblem("This address cannot be read. Check the port and the special characters.") from error
        own_choice = "+" in written and scheme == driver.sqlalchemy.split("+")[0]  # for example mssql+pymssql
        return driver, url.set(drivername=written if own_choice else driver.sqlalchemy)

    def connect(self, name: str, kind: str, address: str) -> DataSource:
        """Opens a database and reads which tables it has. Raises DatabaseProblem with a message for the user."""
        driver, url = self.parse(address)
        database = SqlAlchemyDatabase(driver, url)
        try:
            tables = database.read_tables()
        except DatabaseProblem:
            database.close()
            raise
        if not tables:
            database.close()
            raise DatabaseProblem("The database answers, but it has no tables that this account can see.")
        driver.describe(database, tables)
        return DataSource(name, kind or driver.language.title, database, tables)

