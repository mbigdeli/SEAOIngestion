"""Construction-category filter — must match legacy data_insertion.py semantics."""

from __future__ import annotations

from typing import Any

ALLOWED_DESCRIPTIONS: frozenset[str] = frozenset(
    {
        "G12 - Moteurs, turbines, composants et accessoires connexes",
        "C02 - Ouvrages de génie civil",
        "G31 - Équipement de transport et pièces de rechange",
        "S8 - Contrôle de la qualité, essais et inspections et services de représentants techniques",
        "S5 - Services environnementaux",
        "G19 - Machinerie et outils",
        "S19 - Location à bail ou location d’installations immobilières",
        "G25 - Constructions préfabriquées",
        "G6 - Matériaux de construction",
        "C01 - Bâtiments",
        "Imm1 - Vente de biens immeubles",
        "G25 - Constructions préfabriqués",
        "S3 - Services d’architecture et d’ingénierie",
        "C03 - Autres travaux de construction",
    }
)


def tender_item_matches_construction_filter(item: dict[str, Any]) -> bool:
    if item.get("description", "") in ALLOWED_DESCRIPTIONS:
        return True
    for ac in item.get("additionalClassifications", []) or []:
        if ac.get("description", "") in ALLOWED_DESCRIPTIONS:
            return True
    return False


def release_has_eligible_item(release: dict[str, Any]) -> bool:
    tender = release.get("tender") or {}
    for it in tender.get("items", []) or []:
        if tender_item_matches_construction_filter(it):
            return True
    return False
