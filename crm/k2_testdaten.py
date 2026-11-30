#!/usr/bin/env python3
"""Etappe CRM, Bauschritt K2: Testdaten für die Pipeline der Muster AG. Nur mit Sicherung davor.

Geschichte: Die Muster AG führte ihre Projekte bis November 2026 in einer Excel-Liste. Bei der Einführung
des CRM trägt sie alle Projekte ab CHF 25'000 seit Juli 2026 nach (daher das Erstelldatum 23.11.2026 in Odoo)
und erfasst die neuen Anfragen gleich im CRM. Die Chancen bauen auf den Offerten des Datengenerators auf.

Schritte:
  plan       zeigt, was angelegt würde, schreibt nichts
  benutzer   legt Lea Brunner, Marco Steiner, Reto Kälin an (ohne Passwort), Team «Verkauf»,
             benennt den Odoo-Benutzer «Hermes» in «Manni (KI-Assistent)» um
  chancen    legt die Chancen samt Aktivitäten und Notizen an (bricht ab, wenn es schon Chancen gibt)

Prüffälle C1 bis C4: siehe tests/prueffaelle.md. Prüfung: crm/k2_pruefen.py.

Aufruf: python3 crm/k2_testdaten.py plan|benutzer|chancen
"""

import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data-generator"))
from odoo_client import OdooClient  # noqa: E402

SCHWELLE = 25000
AB_DATUM = "2026-07-01"
BIS_DATUM = "2026-11-01"
TEAM_ID = 1  # «Verkauf»

# Ohne Tracking und ohne Mails: Die Daten werden nachgetragen, niemand soll benachrichtigt werden
STILL = {"tracking_disable": True, "mail_create_nolog": True, "mail_create_nosubscribe": True,
         "mail_notrack": True, "mail_activity_quick_update": True}

LEA, MARCO, RETO = "lea.brunner@muster-ag.local", "marco.steiner@muster-ag.local", "reto.kaelin@muster-ag.local"
VERKAUF = [
    (LEA, "Lea Brunner", "Verkauf Innendienst, Offerten"),
    (MARCO, "Marco Steiner", "Verkauf Innendienst, Kundendienst"),
    (RETO, "Reto Kälin", "Aussendienst, Gemeinden und Bergbahnen"),
]
MANNI_LOGIN, MANNI_NAME = "hermes@muster-ag.local", "Manni (KI-Assistent)"

WAHRSCHEINLICHKEIT = {"Neu": 10, "Qualifiziert": 30, "Offerte": 40, "Verhandlung": 70}
ARTIKELGRUPPEN = {"VE": "Veloparkierung", "BA": "Sitzbänke", "AB": "Abfall und Recycling", "GR": "Begrünung",
                  "PO": "Absperrungen", "ET": "Ersatzteile", "DL": "Montage"}
NACHGETRAGEN = "<p>Nachgetragen bei der Einführung des CRM im November 2026 aus der Projektliste (Excel).</p>"

# Offene Offerten mit besonderer Rolle
VERHANDLUNG = {"S01582": "2026-11-16", "S01601": "2026-11-13"}  # Stufe Verhandlung seit
C2_OFFERTE = "S01589"   # Stadt Brunnmatt: nie nachgefasst, keine Aktivität
C3_OFFERTE = "S01597"   # Wohnbaugenossenschaft Talgarten: Abschlussdatum 15.10.2026 vorbei
C3_DATUM = "2026-10-15"
C4_OFFERTE = "S01605"   # Gemeinde Lindmatt: wird von Lea ein zweites Mal erfasst

NOTIZEN = {  # Notizen der Verkaufsleute an offenen Offerten (Datum, Text)
    "S01582": ("2026-11-16 10:30:00", "Gemeinderat hat das Projekt im Budget 2027 drin. Wünscht 5 % Rabatt, "
               "wenn die Montage im März erfolgt. Intern abklären."),
    "S01601": ("2026-11-13 15:00:00", "Bauamt vergleicht mit einem zweiten Anbieter. Entscheid an der "
               "Stadtratssitzung vom 8. Dezember."),
}


def tag(datum: str, tage: int = 0) -> str:
    return (date.fromisoformat(datum[:10]) + timedelta(days=tage)).isoformat()


def segment(name: str):
    """Merkmal und zuständige Person nach der Zuteilungsregel."""
    if re.search("schul", name, re.I):
        return "Schule", MARCO
    if re.search("Bergbahn|Sesselbahn", name):
        return "Bergbahn", RETO
    if re.search("hotel|Kurhaus", name, re.I):
        return "Hotel", MARCO
    if name.startswith(("Gemeinde", "Stadt")):
        return "Gemeinde", RETO
    if re.search("Garten|Grün|Landschaft", name):
        return "Wiederverkauf", LEA
    if re.search("genossenschaft", name, re.I):
        return "Immobilien", MARCO  # Genossenschaften betreut der Kundendienst
    return "Immobilien", LEA


def verlustgrund(index: int, partner: str, betrag: float) -> str:
    if partner == "Schulgemeinde Hinterberg":
        return "Budget gestrichen"  # passt zu P4, Sparprogramm 2026
    if betrag >= 50000:
        return "Ausschreibung verloren"
    return ["Preis", "Preis", "Projekt verschoben", "Kein Bedarf", "Budget gestrichen"][index % 5]


def titel_aus_positionen(odoo, order_ids):
    """Projekttitel aus den zwei grössten Artikelgruppen einer Offerte."""
    zeilen = odoo.search_read("sale.order.line", [("order_id", "in", order_ids), ("product_id", "!=", False)],
                              ["order_id", "product_id", "price_subtotal"])
    summen = {}
    for z in zeilen:
        treffer = re.match(r"\[(\w\w)-", z["product_id"][1])
        if treffer:
            gruppe = ARTIKELGRUPPEN.get(treffer.group(1), "Diverses")
            summen.setdefault(z["order_id"][0], {}).setdefault(gruppe, 0)
            summen[z["order_id"][0]][gruppe] += z["price_subtotal"]
    titel = {}
    for order_id, gruppen in summen.items():
        rangliste = [g for g, _ in sorted(gruppen.items(), key=lambda x: -x[1]) if g != "Montage"] or ["Montage"]
        titel[order_id] = ", ".join(rangliste[:2])
    return titel


def chancen_planen(odoo):
    """Liefert die Liste der Chancen als Dicts (noch ohne IDs von Benutzern, Stufen usw.)."""
    offerten = odoo.search_read("sale.order", [("date_order", ">=", AB_DATUM), ("date_order", "<", BIS_DATUM),
                                               ("amount_untaxed", ">=", SCHWELLE)],
                                ["name", "state", "partner_id", "amount_untaxed", "date_order"], order="date_order")
    titel = titel_aus_positionen(odoo, [o["id"] for o in offerten])
    chancen, verloren_index = [], 0
    for i, o in enumerate(offerten):
        partner = o["partner_id"][1]
        merkmal, person = segment(partner)
        basis = {"offerte": o["name"], "order_id": o["id"], "partner_id": o["partner_id"][0], "partner": partner,
                 "name": f"{partner}: {titel.get(o['id'], 'Stadtmobiliar')}", "betrag": o["amount_untaxed"],
                 "person": person, "merkmale": [merkmal], "quelle": "E-Mail" if i % 2 == 0 else "Telefon",
                 "geoeffnet": tag(o["date_order"], -7)}
        if o["state"] == "sale":
            chancen.append({**basis, "stufe": "Gewonnen", "abschluss": tag(o["date_order"]),
                            "frist": tag(o["date_order"]), "stufe_seit": tag(o["date_order"])})
        elif o["state"] == "cancel":
            chancen.append({**basis, "stufe": "Offerte", "verloren": verlustgrund(verloren_index, partner,
                                                                                o["amount_untaxed"]),
                            "abschluss": tag(o["date_order"], 21), "frist": tag(o["date_order"], 30),
                            "stufe_seit": tag(o["date_order"])})
            verloren_index += 1
        elif o["state"] == "sent":
            stufe = "Verhandlung" if o["name"] in VERHANDLUNG else "Offerte"
            c = {**basis, "stufe": stufe, "stufe_seit": VERHANDLUNG.get(o["name"], tag(o["date_order"])),
                 "frist": C3_DATUM if o["name"] == C3_OFFERTE else tag(o["date_order"], 90)}
            if o["name"] != C2_OFFERTE:
                c["aktivitaet"] = ("email" if stufe == "Verhandlung" else "call",
                                   f"{'Rückmeldung zu den Konditionen' if stufe == 'Verhandlung' else 'Nachfassen'} "
                                   f"Offerte {o['name']}", tag("2026-11-25", (i * 3) % 14))
            if o["name"] in NOTIZEN:
                c["notiz"] = NOTIZEN[o["name"]]
            if o["name"] == C2_OFFERTE:
                c["pruefall"] = "C2"
            if o["name"] == C3_OFFERTE:
                c["pruefall"] = "C3"
            chancen.append(c)
        # Entwürfe (state draft) haben keinen Betrag über der Schwelle im Zeitraum

    lindmatt = next(c for c in chancen if c["offerte"] == C4_OFFERTE)
    gruppen = lindmatt["name"].split(": ", 1)[1]

    # Frühe Chancen ohne Offerte (Stufen Neu und Qualifiziert)
    chancen += [
        {"name": "Stadt Seefeld: Bahnhofplatz Etappe 2, Veloparkierung, Sitzbänke", "partner": "Stadt Seefeld",
         "betrag": 85000, "person": RETO, "merkmale": ["Gemeinde"], "quelle": "Telefon", "stufe": "Qualifiziert",
         "geoeffnet": "2026-09-15", "stufe_seit": "2026-10-06", "frist": "2027-03-31", "pruefall": "C1",
         "notiz": ("2026-10-06 14:00:00", "Begehung mit dem Bauamt vor Ort. Etappe 2 umfasst die Velostation "
                   "Nord und die Sitzplätze am Brunnen. Budget 2027 ist beantragt, Entscheid des Stadtrats im "
                   "Frühling. Offerte nach Vorliegen der Pläne.")},
        {"name": "Bergbahnen Hochmatt AG: Saison 2027, Ersatz Bänke Bergstation", "partner": "Bergbahnen Hochmatt AG",
         "betrag": 28000, "person": RETO, "merkmale": ["Bergbahn"], "quelle": "Telefon", "stufe": "Qualifiziert",
         "geoeffnet": "2026-11-10", "stufe_seit": "2026-11-12", "frist": "2027-02-26",
         "aktivitaet": ("call", "Bedarf Saison 2027 abstimmen (bestellt jeweils im März)", "2026-12-02")},
        {"name": "Gemeinde Talbach: Budget-Endspurt, Abfallbehälter und Pflanztröge", "partner": "Gemeinde Talbach",
         "betrag": 26000, "person": RETO, "merkmale": ["Gemeinde"], "quelle": "E-Mail", "stufe": "Neu",
         "geoeffnet": "2026-11-12", "stufe_seit": "2026-11-12", "frist": "2026-12-18",
         "aktivitaet": ("call", "Erstkontakt: Mengen und Liefertermin vor Jahresende klären", "2026-11-26")},
        {"name": "Gemeinde Rebstetten: Neugestaltung Dorfplatz", "partner_name": "Gemeinde Rebstetten",
         "kontakt": "Thomas Wyss", "funktion": "Gemeindeschreiber", "email": "t.wyss@gemeinde-rebstetten.example",
         "betrag": 45000, "person": RETO, "merkmale": ["Gemeinde", "Messe 2025"], "quelle": "Messe 2025",
         "stufe": "Neu", "geoeffnet": "2026-11-05", "stufe_seit": "2026-11-05", "frist": "2027-06-30",
         "beschreibung": "<p>Kontakt von der Fachmesse für Gemeinden im Juni 2025. Meldet sich wegen der "
                         "Neugestaltung des Dorfplatzes 2027: Sitzbänke, Pflanztröge, Veloparkierung.</p>",
         "aktivitaet": ("meeting", "Termin vor Ort vereinbaren", "2026-12-04")},
        {"name": "Wohnbaugenossenschaft Lindenhof: Velounterstände Siedlung", "partner_name":
         "Wohnbaugenossenschaft Lindenhof", "kontakt": "Petra Gerber", "funktion": "Geschäftsführerin",
         "email": "p.gerber@wbg-lindenhof.example", "betrag": 35000, "person": MARCO, "merkmale": ["Immobilien"],
         "quelle": "Website", "stufe": "Neu", "geoeffnet": "2026-11-17", "stufe_seit": "2026-11-17",
         "frist": "2027-04-30", "beschreibung": "<p>Anfrage über das Kontaktformular der Website: zwei "
                                                 "Velounterstände mit je 20 Plätzen für die Siedlung.</p>",
         "aktivitaet": ("call", "Erstkontakt: Anzahl Plätze und Standort klären", "2026-11-27")},
        {"name": "Stadt Grünbach: Ausschreibung Stadtmobiliar Seepromenade", "partner_name": "Stadt Grünbach",
         "kontakt": "Beschaffungsstelle", "email": "beschaffung@stadt-gruenbach.example", "betrag": 120000,
         "person": RETO, "merkmale": ["Gemeinde", "Ausschreibung"], "quelle": "Ausschreibung (simap)",
         "stufe": "Neu", "geoeffnet": "2026-11-16", "stufe_seit": "2026-11-16", "frist": "2027-01-29",
         "beschreibung": "<p>Offenes Verfahren auf simap.ch. Bänke, Abfallbehälter und Veloparkierung für die "
                         "neue Seepromenade. Eingabefrist 11. Dezember 2026.</p>",
         "aktivitaet": ("todo", "Eingabe vorbereiten (Frist 11.12.2026)", "2026-12-01")},
        {"name": f"Lindmatt: Anfrage {gruppen}", "partner_name": "Gemeinde Lindmatt", "kontakt": "Bauamt Lindmatt",
         "email": "bauamt@gemeinde-lindmatt.example", "betrag": round(lindmatt["betrag"], -3), "person": LEA,
         "merkmale": ["Gemeinde"], "quelle": "E-Mail", "stufe": "Neu", "geoeffnet": "2026-11-18",
         "stufe_seit": "2026-11-18", "frist": "2027-01-15", "pruefall": "C4",
         "beschreibung": f"<p>Mail an info@: Das Bauamt fragt nach dem Stand zu {gruppen}.</p>",
         "aktivitaet": ("call", "Rückruf Bauamt Lindmatt", "2026-11-30")},
    ]
    return chancen


def plan(odoo):
    chancen = chancen_planen(odoo)
    zaehler = {}
    for c in chancen:
        art = "verloren" if "verloren" in c else c["stufe"]
        zaehler[art] = zaehler.get(art, 0) + 1
        person = c["person"].split("@")[0]
        extra = f"  [{c['pruefall']}]" if "pruefall" in c else ""
        extra += f"  Verlust: {c['verloren']}" if "verloren" in c else ""
        extra += "  Aktivität" if "aktivitaet" in c else ""
        print(f"{art:<12} {c.get('offerte', '-'):<7} {c['betrag']:>9,.0f}  {person:<14} {c['name'][:70]}{extra}")
    print(f"\n{len(chancen)} Chancen:", ", ".join(f"{k} {v}" for k, v in zaehler.items()))


def benutzer(odoo):
    def gruppe(modul, name):
        return odoo.search_read("ir.model.data", [("module", "=", modul), ("name", "=", name),
                                                  ("model", "=", "res.groups")], ["res_id"])[0]["res_id"]
    gruppen = [gruppe("base", "group_user"), gruppe("sales_team", "group_sale_salesman")]
    for login, name, funktion in VERKAUF:
        vorhanden = odoo.search_read("res.users", [("login", "=", login)], ["id"])
        if vorhanden:
            uid = vorhanden[0]["id"]
            print(f"{name}: schon vorhanden (id {uid})")
        else:
            # Gruppen ausdrücklich setzen: Die Vorlage base.default_user gäbe sonst Administratorrechte mit
            uid = odoo.call("res.users", "create", {
                "login": login, "name": name, "email": login, "lang": "de_CH", "tz": "Europe/Zurich",
                "notification_type": "inbox", "groups_id": [(6, 0, gruppen)]}, context=STILL)
            print(f"{name}: angelegt (id {uid}), ohne Passwort")
        partner_id = odoo.search_read("res.users", [("id", "=", uid)], ["partner_id"])[0]["partner_id"][0]
        odoo.call("res.partner", "write", [partner_id], {"function": funktion})
        odoo.call("crm.team", "write", [TEAM_ID], {"member_ids": [(4, uid)]})
        namen = sorted(g["full_name"] for g in odoo.search_read(
            "res.groups", [("users", "in", uid)], ["full_name"]))
        heikel = [n for n in namen if any(w in n.lower() for w in ("administrator", "einstellungen", "manager",
                                                                  "alle dokumente", "settings"))]
        print(f"  {len(namen)} Gruppen{', ACHTUNG: ' + ', '.join(heikel) if heikel else ', keine weitgehenden'}")
    manni = odoo.search_read("res.users", [("login", "=", MANNI_LOGIN)], ["id", "name"])[0]
    if manni["name"] != MANNI_NAME:
        odoo.call("res.users", "write", [manni["id"]], {"name": MANNI_NAME})
    print(f"Benutzer {MANNI_LOGIN} heisst jetzt «{MANNI_NAME}» (id {manni['id']})")


def ids_holen(odoo):
    def xmlid(ref):
        modul, name = ref.split(".")
        return odoo.search_read("ir.model.data", [("module", "=", modul), ("name", "=", name)], ["res_id"])[0]["res_id"]
    nutzer = {u["login"]: u for u in odoo.search_read("res.users", [("login", "in", [v[0] for v in VERKAUF])],
                                                      ["id", "login", "partner_id"])}
    if len(nutzer) != 3:
        raise SystemExit("Zuerst den Schritt «benutzer» ausführen.")
    stufen = {s["name"]: s["id"] for s in odoo.search_read("crm.stage", [], ["name"])}
    gruende = {r["name"]: r["id"] for r in odoo.search_read("crm.lost.reason", [], ["name"])}
    merkmale = {}
    for name in ["Gemeinde", "Schule", "Bergbahn", "Hotel", "Immobilien", "Wiederverkauf", "Messe 2025",
                 "Ausschreibung"]:
        t = odoo.search_read("crm.tag", [("name", "=", name)], ["id"])
        merkmale[name] = t[0]["id"] if t else odoo.call("crm.tag", "create", {"name": name})
    quellen = {}
    for name in ["E-Mail", "Telefon", "Messe 2025", "Website", "Ausschreibung (simap)"]:
        q = odoo.search_read("utm.source", [("name", "=", name)], ["id"])
        quellen[name] = q[0]["id"] if q else odoo.call("utm.source", "create", {"name": name})
    typen = {k: xmlid(f"mail.mail_activity_data_{k}") for k in ("call", "email", "todo", "meeting")}
    partner = {p["name"]: p["id"] for p in odoo.search_read("res.partner", [("customer_rank", ">", 0),
                                                                             ("is_company", "=", True)], ["name"])}
    return {"nutzer": nutzer, "stufen": stufen, "gruende": gruende, "merkmale": merkmale, "quellen": quellen,
            "typen": typen, "partner": partner, "lead_model": odoo.search_read(
                "ir.model", [("model", "=", "crm.lead")], ["id"])[0]["id"],
            "notiz": xmlid("mail.mt_note")}


def chancen(odoo):
    bestand = odoo.call("crm.lead", "search_count", [], context={"active_test": False})
    if bestand:
        raise SystemExit(f"Es gibt schon {bestand} Chancen (auch archivierte). Abbruch, nichts geschrieben.")
    ids = ids_holen(odoo)
    liste = chancen_planen(odoo)
    for c in liste:
        person = ids["nutzer"][c["person"]]
        werte = {
            "name": c["name"], "type": "opportunity", "team_id": TEAM_ID, "user_id": person["id"],
            "stage_id": ids["stufen"][c["stufe"]], "expected_revenue": c["betrag"],
            "date_deadline": c["frist"], "date_open": f"{c['geoeffnet']} 08:00:00",
            "tag_ids": [(6, 0, [ids["merkmale"][m] for m in c["merkmale"]])],
            "source_id": ids["quellen"][c["quelle"]],
            "description": c.get("beschreibung", "") + (NACHGETRAGEN if "offerte" in c else ""),
        }
        if c["stufe"] in WAHRSCHEINLICHKEIT:
            werte["probability"] = WAHRSCHEINLICHKEIT[c["stufe"]]
        if "partner_id" in c or c.get("partner") in ids["partner"]:
            werte["partner_id"] = c.get("partner_id") or ids["partner"][c["partner"]]
        else:
            werte.update({"partner_name": c["partner_name"], "contact_name": c.get("kontakt"),
                          "function": c.get("funktion"), "email_from": c["email"]})
        lead_id = odoo.call("crm.lead", "create", werte, context=STILL)

        # Daten, die Odoo beim Anlegen selbst setzt, auf den Stand der Geschichte bringen
        nachher = {"date_last_stage_update": f"{c['stufe_seit']} 08:00:00"}
        if c["stufe"] == "Gewonnen":
            nachher["date_closed"] = f"{c['abschluss']} 08:00:00"
        odoo.call("crm.lead", "write", [lead_id], nachher, context=STILL)
        if "verloren" in c:
            odoo.call("crm.lead", "write", [lead_id], {
                "active": False, "probability": 0, "lost_reason_id": ids["gruende"][c["verloren"]]}, context=STILL)
            # Odoo setzt das Abschlussdatum beim Archivieren auf jetzt, darum getrennt danach schreiben
            # (Befund Manni in der Nullmessung K3, 23.11.2026)
            odoo.call("crm.lead", "write", [lead_id], {"date_closed": f"{c['abschluss']} 08:00:00"}, context=STILL)
        if "order_id" in c:
            odoo.call("sale.order", "write", [c["order_id"]], {"opportunity_id": lead_id}, context=STILL)
        if "aktivitaet" in c:
            typ, text, frist = c["aktivitaet"]
            odoo.call("mail.activity", "create", {
                "res_model_id": ids["lead_model"], "res_id": lead_id, "activity_type_id": ids["typen"][typ],
                "summary": text, "date_deadline": frist, "user_id": person["id"]}, context=STILL)
        if "notiz" in c:
            zeit, text = c["notiz"]
            odoo.call("mail.message", "create", {
                "model": "crm.lead", "res_id": lead_id, "message_type": "comment", "subtype_id": ids["notiz"],
                "body": f"<p>{text}</p>", "date": zeit, "author_id": person["partner_id"][0]}, context=STILL)
        print(f"id {lead_id:>3}  {c['stufe'] if 'verloren' not in c else 'verloren':<12} {c['name'][:70]}"
              f"{'  [' + c['pruefall'] + ']' if 'pruefall' in c else ''}")
    print(f"{len(liste)} Chancen angelegt. Prüfen mit: python3 crm/k2_pruefen.py")


SCHRITTE = {"plan": plan, "benutzer": benutzer, "chancen": chancen}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in SCHRITTE:
        raise SystemExit(__doc__)
    odoo = OdooClient()
    odoo.login()
    SCHRITTE[sys.argv[1]](odoo)
