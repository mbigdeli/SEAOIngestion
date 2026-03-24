from core.rules.construction_filter import release_has_eligible_item


def test_release_has_eligible_item_positive():
    rel = {
        "tender": {
            "items": [{"description": "C01 - Bâtiments"}],
        }
    }
    assert release_has_eligible_item(rel)


def test_release_has_eligible_item_negative():
    rel = {"tender": {"items": [{"description": "Other"}]}}
    assert not release_has_eligible_item(rel)
