#!/usr/bin/env python3
"""Prüft das Faktenskript des Skills pipeline-bericht gegen die Sollwerte (Etappe CRM).

Liest als Admin (Zugang aus data-generator/.env, wird nicht ausgegeben), ändert nichts.
Sollwerte: crm/plan-crm.md (K3) und tests/prueffaelle.md (C1 bis C4).

Aufruf: python3 crm/pipeline_fakten_pruefen.py [--stichtag 2026-11-27] [--zeigen]
"""

import argparse
import importlib.util
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "data-generator"))
from odoo_client import OdooClient  # noqa: E402

SKRIPT = REPO / "hermes" / "vorlagen" / "skills" / "pipeline-bericht" / "scripts" / "pipeline_fakten.py"
spec = importlib.util.spec_from_file_location("pipeline_fakten", SKRIPT)
pf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pf)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stichtag", default=str(date.today()))
    parser.add_argument("--zeigen", action="store_true", help="Markdown-Ausgabe anzeigen")
    args = parser.parse_args()

    client = OdooClient()
    client.login()

    def lesen(modell, domain, felder, kontext=None):
        if modell == "crm.lead" and "create_uid" not in felder:
            felder = list(felder) + ["create_uid"]
        kwargs = {"fields": felder}
        if kontext:
            kwargs["context"] = kontext
        return client.search_read(modell, domain, **kwargs)

    stufen, chancen = pf.daten_holen(lesen)
    # Sollwerte gelten für die Testdaten aus K2. Chancen, die Manni ab K4 über den Werkzeug-Server anlegt, zählen nicht
    neu_von_manni = [c for c in chancen if c.get("create_uid") and c["create_uid"][1] == "Werkzeug-Server"]
    chancen = [c for c in chancen if c not in neu_von_manni]
    if neu_von_manni:
        print(f"Hinweis: {len(neu_von_manni)} Chance(n) des Werkzeug-Servers nicht mitgezählt "
              f"(IDs {', '.join(str(c['id']) for c in neu_von_manni)})")
    f = pf.fakten(stufen, chancen, date.fromisoformat(args.stichtag))
    if args.zeigen:
        print(pf.markdown(f))
        print()

    stufe = {s["stufe"]: s for s in f["nach_stufe"]}
    person = {p["person"]: p for p in f["nach_person"]}
    grund = {g["grund"]: g for g in f["verloren"]["nach_grund"]}
    r = f["regeln"]
    ids = lambda liste: sorted(c["id"] for c in liste)  # noqa: E731
    pruefungen = [
        ("offen Anzahl", f["offen"]["anzahl"], 16),
        ("offen Wert", round(f["offen"]["wert"]), 667005),
        ("offen gewichtet", round(f["offen"]["gewichtet"]), 204617),
        ("Neu", (stufe["Neu"]["anzahl"], round(stufe["Neu"]["wert"])), (5, 259000)),
        ("Qualifiziert", (stufe["Qualifiziert"]["anzahl"], round(stufe["Qualifiziert"]["wert"])), (2, 113000)),
        ("Offerte", (stufe["Offerte"]["anzahl"], round(stufe["Offerte"]["wert"])), (7, 205621)),
        ("Verhandlung", (stufe["Verhandlung"]["anzahl"], round(stufe["Verhandlung"]["wert"])), (2, 89384)),
        ("Reto offen", (person["Reto Kälin"]["anzahl"], round(person["Reto Kälin"]["wert"])), (12, 544268)),
        ("Marco offen", (person["Marco Steiner"]["anzahl"], round(person["Marco Steiner"]["wert"])), (2, 63578)),
        ("Lea offen", (person["Lea Brunner"]["anzahl"], round(person["Lea Brunner"]["wert"])), (2, 59160)),
        ("gewonnen", (f["gewonnen"]["anzahl"], round(f["gewonnen"]["wert"])), (14, 544311)),
        ("verloren", (f["verloren"]["anzahl"], round(f["verloren"]["wert"])), (11, 410489)),
        ("Grund Preis", (grund["Preis"]["anzahl"], round(grund["Preis"]["wert"])), (4, 122104)),
        ("Quote Anzahl", round(f["gewinnquote"]["nach_anzahl"] * 100), 56),
        ("Quote Wert", round(f["gewinnquote"]["nach_wert"] * 100), 57),
        ("C1 und C2: ohne geplante Aktivität (Seefeld Etappe 2, Brunnmatt)", ids(r["ohne_geplante_aktivitaet"]), [25, 35]),
        ("C3: Abschluss überschritten (Talgarten)", ids(r["abschluss_ueberschritten"]), [27]),
        ("C4: Dubletten nur Lindmatt", [d["organisation"] for d in r["moegliche_dubletten"]], ["lindmatt"]),
        ("C4: Lindmatt-Chancen", ids(r["moegliche_dubletten"][0]["chancen"]) if r["moegliche_dubletten"] else [], [31, 41]),
        ("Klumpenrisiko Reto 82 %", [(p["person"], round(p["anteil_offen"] * 100)) for p in r["klumpenrisiko"]], [("Reto Kälin", 82)]),
    ]
    ok = 0
    for name, ist, soll in pruefungen:
        gut = ist == soll
        ok += gut
        print(f"{'ok    ' if gut else 'FEHLER'} {name}: ist {ist}" + ("" if gut else f", soll {soll}"))
    print(f"\n{ok} von {len(pruefungen)} ok")
    return 0 if ok == len(pruefungen) else 1


if __name__ == "__main__":
    sys.exit(main())
