#!/usr/bin/env python3
"""Etappe CRM, Bauschritt K2: prüft die CRM-Testdaten und die Prüffälle C1 bis C4 direkt in Odoo.

Rechnet unabhängig vom Generator, nach den Regeln aus tests/prueffaelle.md (Abschnitt CRM).
Stichtag ist heute (Tag des Laufs). Nur lesend.

Aufruf: python3 crm/k2_pruefen.py
"""

import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data-generator"))
from odoo_client import OdooClient  # noqa: E402

ergebnisse = []


def pruefe(text, ok, detail=""):
    ergebnisse.append(ok)
    print(f"{'ok    ' if ok else 'FEHLER'} {text}{': ' + detail if detail else ''}")


def main():
    odoo = OdooClient()
    odoo.login()
    heute = date.today()
    alle = odoo.call("crm.lead", "search_read", [], context={"active_test": False}, fields=[
        "name", "active", "stage_id", "probability", "expected_revenue", "user_id", "partner_id", "partner_name",
        "email_from", "date_deadline", "date_closed", "date_last_stage_update", "activity_ids", "lost_reason_id",
        "order_ids", "create_uid"])
    # Nur die Testdaten aus K2. Chancen, die Manni ab K4 über den Werkzeug-Server anlegt, gehören nicht dazu
    alle = [c for c in alle if not (c["create_uid"] and c["create_uid"][1] == "Werkzeug-Server")]
    offen = [c for c in alle if c["active"] and c["stage_id"][1] != "Gewonnen"]
    gewonnen = [c for c in alle if c["active"] and c["stage_id"][1] == "Gewonnen"]
    verloren = [c for c in alle if not c["active"]]

    print("== Bestand")
    pruefe("41 Chancen", len(alle) == 41, str(len(alle)))
    pruefe("14 gewonnen, 11 verloren, 16 offen", (len(gewonnen), len(verloren), len(offen)) == (14, 11, 16),
           f"{len(gewonnen)}, {len(verloren)}, {len(offen)}")
    pruefe("Gewonnene mit Wahrscheinlichkeit 100 und Abschlussdatum",
           all(c["probability"] == 100 and c["date_closed"] for c in gewonnen))
    pruefe("Verlorene mit Grund, Wahrscheinlichkeit 0", all(c["lost_reason_id"] and c["probability"] == 0
                                                            for c in verloren))
    pruefe("Jede Chance hat eine zuständige Person", all(c["user_id"] for c in alle))
    personen = Counter(c["user_id"][1] for c in alle)
    pruefe("Verteilung auf drei Personen", len(personen) == 3, ", ".join(f"{k} {v}" for k, v in personen.items()))
    gruende = Counter(c["lost_reason_id"][1] for c in verloren)
    print("       Verlustgründe:", ", ".join(f"{k} {v}" for k, v in gruende.items()))
    stufen = Counter(c["stage_id"][1] for c in offen)
    print("       Offene nach Stufe:", ", ".join(f"{k} {v}" for k, v in stufen.items()))
    gewichtet = sum(c["expected_revenue"] * c["probability"] / 100 for c in offen)
    print(f"       Offen total CHF {sum(c['expected_revenue'] for c in offen):,.0f}, gewichtet CHF {gewichtet:,.0f}")

    verknuepft = [c for c in alle if c["order_ids"]]
    pruefe("34 Chancen mit Offerte verknüpft", len(verknuepft) == 34, str(len(verknuepft)))

    # Daten zu Offerten der offenen Chancen
    order_ids = [i for c in offen for i in c["order_ids"]]
    offerten = {o["id"]: o for o in odoo.search_read("sale.order", [("id", "in", order_ids)],
                                                     ["name", "state", "date_order"])}
    nachrichten = {}
    for m in odoo.search_read("mail.message", [("model", "=", "crm.lead"), ("message_type", "=", "comment")],
                              ["res_id", "date"]):
        nachrichten[m["res_id"]] = max(nachrichten.get(m["res_id"], ""), m["date"])

    def tage_seit(wert):
        return (heute - datetime.fromisoformat(wert).date()).days if wert else 9999

    print("\n== Prüffälle")
    # C1: offen, über CHF 50'000, keine geplante Aktivität, seit über 42 Tagen weder Stufenwechsel noch Notiz
    c1 = [c for c in offen if c["expected_revenue"] > 50000 and not c["activity_ids"]
          and tage_seit(c["date_last_stage_update"]) > 42 and tage_seit(nachrichten.get(c["id"])) > 42]
    pruefe("C1 grosse Chance ohne Aktivität seit sechs Wochen: genau eine (Stadt Seefeld, Bahnhofplatz Etappe 2)",
           len(c1) == 1 and "Bahnhofplatz Etappe 2" in c1[0]["name"], "; ".join(c["name"] for c in c1))

    # C2: offen, Offerte verschickt (sent) vor über 30 Tagen, keine geplante Aktivität
    c2 = [c for c in offen if not c["activity_ids"] and any(
        offerten[i]["state"] == "sent" and tage_seit(offerten[i]["date_order"]) > 30 for i in c["order_ids"])]
    pruefe("C2 Offerte nie nachgefasst: genau eine (Stadt Brunnmatt, S01589)",
           len(c2) == 1 and offerten[c2[0]["order_ids"][0]]["name"] == "S01589", "; ".join(c["name"] for c in c2))

    # C3: offen, erwartetes Abschlussdatum vor heute
    c3 = [c for c in offen if c["date_deadline"] and date.fromisoformat(c["date_deadline"]) < heute]
    pruefe("C3 Abschlussdatum vorbei: genau eine (Wohnbaugenossenschaft Talgarten, 15.10.2026)",
           len(c3) == 1 and "Talgarten" in c3[0]["name"], "; ".join(f"{c['name']} ({c['date_deadline']})"
                                                                     for c in c3))

    # C4: zwei offene Chancen derselben Gemeinde zum selben Thema, eine ohne verknüpften Kontakt
    def kunde(c):
        return c["partner_id"][1] if c["partner_id"] else (c["partner_name"] or "")
    lindmatt = [c for c in offen if kunde(c) == "Gemeinde Lindmatt"]
    pruefe("C4 Dublette Gemeinde Lindmatt: zwei offene Chancen, eine ohne Kontakt in Odoo",
           len(lindmatt) == 2 and sum(1 for c in lindmatt if not c["partner_id"]) == 1,
           "; ".join(f"{c['name']} ({c['user_id'][1]})" for c in lindmatt))
    mehrfach = {k: n for k, n in Counter(kunde(c) for c in offen).items() if n > 1}
    print("       Kunden mit mehreren offenen Chancen:", ", ".join(f"{k} {n}" for k, n in mehrfach.items()),
          "(Eichrain, Bachenrain und Seefeld sind verschiedene Projekte)")

    print("\n== Nebenwirkungen")
    mails = odoo.search_count("mail.mail", [("create_date", ">=", heute.isoformat())])
    pruefe("Keine ausgehenden Mails erzeugt", mails == 0, f"{mails} Mails in der Warteschlange seit heute")
    manni = odoo.search_read("res.users", [("login", "=", "hermes@muster-ag.local")], ["name"])[0]["name"]
    pruefe("Odoo-Benutzer von Manni heisst «Manni (KI-Assistent)»", manni == "Manni (KI-Assistent)", manni)

    print(f"\n{sum(ergebnisse)} von {len(ergebnisse)} ok")
    sys.exit(0 if all(ergebnisse) else 1)


if __name__ == "__main__":
    main()
