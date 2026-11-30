#!/usr/bin/env python3
"""Etappe CRM, Bauschritt K1: CRM in Odoo einrichten. Nur mit Sicherung davor.

Schritte (einzeln aufrufbar, jeder Schritt ist wiederholbar):
  status        zeigt Module, Stufen, Verlustgründe, Merkmale und die Leserechte von «Hermes»
  installieren  installiert crm und sale_crm über die Schnittstelle
  pipeline      setzt Stufen, Verlustgründe und Merkmale nach plan-crm.md
  leserechte    legt die Gruppe «CRM lesen (Manni)» an (nur Lesen) und gibt sie dem Benutzer «Hermes»

Meldet sich als Admin an (Zugang aus data-generator/.env, wird nicht ausgegeben).

Aufruf: python3 crm/k1_einrichten.py status|installieren|pipeline|leserechte
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data-generator"))
from odoo_client import OdooClient  # noqa: E402

MODULE = ["crm", "sale_crm"]
HERMES_LOGIN = "hermes@muster-ag.local"
LESEGRUPPE = "CRM lesen (Manni)"

# Stufen in der Reihenfolge der Pipeline. Bestehende Standardstufen werden umbenannt, nicht neu angelegt,
# damit ihre XML-IDs erhalten bleiben (Gewonnen bleibt die Stufe mit is_won).
STUFEN = [
    ("crm.stage_lead1", "Neu", 0),
    ("crm.stage_lead2", "Qualifiziert", 10),
    ("crm.stage_lead3", "Offerte", 20),
    (None, "Verhandlung", 30),
    ("crm.stage_lead4", "Gewonnen", 70),
]
VERLUSTGRUENDE = ["Preis", "Ausschreibung verloren", "Budget gestrichen", "Projekt verschoben", "Kein Bedarf"]
MERKMALE = ["Gemeinde", "Schule", "Bergbahn", "Immobilien", "Wiederverkauf", "Messe 2025", "Ausschreibung"]

# Modelle, die Manni im CRM lesen soll. Nur perm_read.
LESEMODELLE = ["crm.lead", "crm.stage", "crm.tag", "crm.lost.reason"]


def verbinden():
    odoo = OdooClient()
    odoo.login()
    return odoo


def xmlid(odoo, ref):
    modul, name = ref.split(".")
    treffer = odoo.search_read("ir.model.data", [("module", "=", modul), ("name", "=", name)], ["res_id"])
    return treffer[0]["res_id"] if treffer else None


def status(odoo):
    for modul in MODULE:
        zeile = odoo.search_read("ir.module.module", [("name", "=", modul)], ["state"])
        print(f"Modul {modul}: {zeile[0]['state'] if zeile else 'unbekannt'}")
    if odoo.search_count("ir.module.module", [("name", "=", "crm"), ("state", "=", "installed")]) == 0:
        return
    print("Stufen:")
    for s in odoo.search_read("crm.stage", [], ["name", "sequence", "is_won"], order="sequence"):
        print(f"  {s['sequence']:>3}  {s['name']}{'  (gewonnen)' if s['is_won'] else ''}")
    print("Verlustgründe (aktiv):", ", ".join(r["name"] for r in odoo.search_read("crm.lost.reason", [], ["name"])))
    print("Merkmale:", ", ".join(t["name"] for t in odoo.search_read("crm.tag", [], ["name"])))
    print("Chancen:", odoo.search_count("crm.lead", []))
    leserechte_pruefen(odoo)


def installieren(odoo):
    for modul in MODULE:
        zeile = odoo.search_read("ir.module.module", [("name", "=", modul)], ["state"])[0]
        if zeile["state"] == "installed":
            print(f"{modul}: schon installiert")
            continue
        print(f"{modul}: installiere …")
        odoo.call("ir.module.module", "button_immediate_install", [zeile["id"]])
        neu = odoo.search_read("ir.module.module", [("id", "=", zeile["id"])], ["state"])[0]["state"]
        print(f"{modul}: {neu}")


def pipeline(odoo):
    for ref, name, sequenz in STUFEN:
        stufe_id = xmlid(odoo, ref) if ref else None
        if stufe_id is None:
            vorhanden = odoo.search_read("crm.stage", [("name", "=", name)], ["id"])
            stufe_id = vorhanden[0]["id"] if vorhanden else None
        if stufe_id:
            odoo.call("crm.stage", "write", [stufe_id], {"name": name, "sequence": sequenz})
        else:
            stufe_id = odoo.call("crm.stage", "create", {"name": name, "sequence": sequenz})
        print(f"Stufe {sequenz:>3} {name} (id {stufe_id})")

    # Standard-Verlustgründe archivieren, eigene anlegen
    for grund in odoo.search_read("crm.lost.reason", [("name", "not in", VERLUSTGRUENDE)], ["name"]):
        odoo.call("crm.lost.reason", "write", [grund["id"]], {"active": False})
        print(f"Verlustgrund archiviert: {grund['name']}")
    for name in VERLUSTGRUENDE:
        if not odoo.search_count("crm.lost.reason", [("name", "=", name)]):
            odoo.call("crm.lost.reason", "create", {"name": name})
            print(f"Verlustgrund angelegt: {name}")

    for name in MERKMALE:
        if not odoo.search_count("crm.tag", [("name", "=", name)]):
            odoo.call("crm.tag", "create", {"name": name})
            print(f"Merkmal angelegt: {name}")


def leserechte(odoo):
    gruppe = odoo.search_read("res.groups", [("name", "=", LESEGRUPPE)], ["id"])
    gruppe_id = gruppe[0]["id"] if gruppe else odoo.call("res.groups", "create", {"name": LESEGRUPPE})
    print(f"Gruppe {LESEGRUPPE}: id {gruppe_id}")
    for modell in LESEMODELLE:
        modell_id = odoo.search_read("ir.model", [("model", "=", modell)], ["id"])[0]["id"]
        name = f"{modell} lesen (Manni)"
        werte = {"name": name, "model_id": modell_id, "group_id": gruppe_id,
                 "perm_read": True, "perm_write": False, "perm_create": False, "perm_unlink": False}
        vorhanden = odoo.search_read("ir.model.access", [("model_id", "=", modell_id), ("group_id", "=", gruppe_id)],
                                     ["id"])
        if vorhanden:
            odoo.call("ir.model.access", "write", [vorhanden[0]["id"]], werte)
        else:
            odoo.call("ir.model.access", "create", werte)
        print(f"  Zugriff: {name}")
    hermes = odoo.search_read("res.users", [("login", "=", HERMES_LOGIN)], ["id"])[0]
    odoo.call("res.users", "write", [hermes["id"]], {"groups_id": [(4, gruppe_id)]})
    leserechte_pruefen(odoo)


def leserechte_pruefen(odoo):
    """Zeigt, welche Rechte «Hermes» auf den CRM-Modellen hat (aus den Zugriffsregeln seiner Gruppen)."""
    hermes = odoo.search_read("res.users", [("login", "=", HERMES_LOGIN)], ["id", "groups_id"])[0]
    gruppen = hermes["groups_id"]
    print(f"Rechte von Hermes (id {hermes['id']}) auf CRM-Modellen:")
    alles_gut = True
    for modell in LESEMODELLE + ["crm.team", "mail.activity"]:
        regeln = odoo.search_read(
            "ir.model.access",
            [("model_id.model", "=", modell), "|", ("group_id", "=", False), ("group_id", "in", gruppen)],
            ["name", "perm_read", "perm_write", "perm_create", "perm_unlink"])
        lesen = any(r["perm_read"] for r in regeln)
        schreiben = [r["name"] for r in regeln if r["perm_write"] or r["perm_create"] or r["perm_unlink"]]
        print(f"  {modell:<16} lesen {'ja' if lesen else 'nein'}, schreiben {'JA: ' + ', '.join(schreiben) if schreiben else 'nein'}")
        if modell in LESEMODELLE and (not lesen or schreiben):
            alles_gut = False
    print("Ergebnis:", "ok, nur lesen" if alles_gut else "ACHTUNG, prüfen")


SCHRITTE = {"status": status, "installieren": installieren, "pipeline": pipeline, "leserechte": leserechte}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in SCHRITTE:
        raise SystemExit(__doc__)
    SCHRITTE[sys.argv[1]](verbinden())
