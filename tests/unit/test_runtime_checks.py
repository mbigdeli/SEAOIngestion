from infrastructure.runtime_checks import evaluate_environment, environment_ready


def test_evaluate_environment_has_stable_keys():
    rows = evaluate_environment()
    keys = [r.key for r in rows]
    assert keys == ["python_packages", "odbc_driver"]
    assert all(hasattr(r, "ok") for r in rows)
    assert isinstance(environment_ready(rows), bool)
