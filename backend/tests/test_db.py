"""Names of tables and columns are the only thing ever written into a query; values are passed apart."""
import pytest

import db


def test_plain_names_go_into_a_query():
    assert db.sql("SELECT {columns} FROM {table} WHERE {key}=?", columns=["id", "name"], table="wallets", key="id") \
        == "SELECT id, name FROM wallets WHERE id=?"
    assert db.sql("UPDATE {table} SET {sets}", table="wallets", sets=["name=?", "budget=?"]) == "UPDATE wallets SET name=?, budget=?"


@pytest.mark.parametrize("bad", ["wallets; DROP TABLE wallets", "wallets--", "name FROM wallets", "a,b", "", "x='1'", "id\n"])
def test_anything_else_is_refused(bad):
    with pytest.raises(ValueError):
        db.sql("SELECT * FROM {table}", table=bad)
    with pytest.raises(ValueError):
        db.sql("SELECT {columns} FROM wallets", columns=["id", bad])


def test_a_column_name_that_is_not_plain_never_reaches_the_books(client):
    with db.get_db() as conn, pytest.raises(ValueError):
        db.insert(conn, "wallets", {"id": "x", "name) VALUES ('a', 'b'); --": "y"})
