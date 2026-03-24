from unittest.mock import patch

from adapters.database.odbc_driver import resolve_sql_server_odbc_driver


@patch("adapters.database.odbc_driver.list_sql_server_odbc_drivers")
def test_resolve_prefers_saved_when_installed(mock_list):
    mock_list.return_value = [
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 18 for SQL Server",
    ]
    r = resolve_sql_server_odbc_driver("ODBC Driver 17 for SQL Server")
    assert r.driver_name == "ODBC Driver 17 for SQL Server"


@patch("adapters.database.odbc_driver.list_sql_server_odbc_drivers")
def test_resolve_picks_highest_when_saved_missing(mock_list):
    mock_list.return_value = [
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 18 for SQL Server",
    ]
    r = resolve_sql_server_odbc_driver("ODBC Driver 99 for SQL Server")
    assert r.driver_name == "ODBC Driver 18 for SQL Server"


@patch("adapters.database.odbc_driver.list_sql_server_odbc_drivers")
def test_resolve_picks_highest_when_no_saved(mock_list):
    mock_list.return_value = [
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 18 for SQL Server",
    ]
    r = resolve_sql_server_odbc_driver(None)
    assert r.driver_name == "ODBC Driver 18 for SQL Server"


@patch("adapters.database.odbc_driver.list_sql_server_odbc_drivers")
def test_resolve_empty_when_none_installed(mock_list):
    mock_list.return_value = []
    r = resolve_sql_server_odbc_driver("ODBC Driver 18 for SQL Server")
    assert r.driver_name is None
