#!/usr/bin/env python3
"""Parseur des plannings de crèche de Suzanne (.docx « Mois AAAA Suzanne.docx »).

Le document contient un ou plusieurs calendriers mensuels (tableaux Word). Chaque case :
    "12  Arrivée : 8h30  Départ : 17h"   -> crèche 08:30-17:00
    "7  Vacances" / "30  CONGES"         -> congé
    "23  Crèche fermée"                  -> crèche fermée
    "3"                                  -> pas de crèche (dans le mois principal)

Règle :
  - mois PRINCIPAL (celui du nom de fichier / sujet du mail) : chaque jour du mois est couvert,
    une case vide = pas de crèche ce jour-là ;
  - AUTRES mois présents dans le document (souvent le mois précédent, partiellement rempli
    pour une modification) : seules les cases NON vides sont prises en compte.

Usage :
    python3 tools/parse_creche.py "Décembre 2026 Suzanne.docx" --received 2026-11-11T14:16:27Z \
        --source "..." -o out.json [--main-month 2026-12]
"""
from __future__ import annotations

import argparse
import calendar
import os
import re
import sys
from datetime import date

import docx

sys.path.insert(0, os.path.dirname(__file__))
from common import month_from_text, save_extraction, year_from_text  # noqa: E402

TIME = r"(\d{1,2})\s*[hH:]\s*(\d{2})?"


def hhmm(m):
    return f"{int(m.group(1)):02d}:{int(m.group(2) or 0):02d}"


def parse_cell(text: str):
    """Renvoie (jour, entrée|None) ou None si la case n'a pas de numéro de jour."""
    t = " ".join(text.split())
    m = re.match(r"^(\d{1,2})\b\s*(.*)$", t)
    if not m:
        return None
    day, rest = int(m.group(1)), m.group(2).strip()
    if not rest:
        return day, None
    low = rest.lower()
    if "ferm" in low:
        return day, {"type": "ferme", "label": "Crèche fermée"}
    if "vacance" in low or "cong" in low:
        return day, {"type": "conge", "label": "Congé (pas de crèche)"}
    a = re.search(r"arriv\w*\s*:?\s*" + TIME, rest, re.I)
    d = re.search(r"d[ée]part\w*\s*:?\s*" + TIME, rest, re.I)
    if a or d:
        e = {"type": "creche", "label": "Crèche"}
        if a:
            e["start"] = hhmm(a)
        if d:
            e["end"] = hhmm(d)
        return day, e
    return day, {"type": "autre", "label": rest}


def parse(path: str, main_month: str | None):
    doc = docx.Document(path)
    if not main_month:
        name = os.path.basename(path)
        mo, yr = month_from_text(name), year_from_text(name)
        if mo and yr:
            main_month = f"{yr}-{mo:02d}"
    months = []
    for t in doc.tables:
        title = " ".join(c.text for c in t.rows[0].cells)
        # la 1re ligne ressemble à « ◄ Août | Septembre 2026 | ... | Octobre ► »
        mid = [c.text for c in t.rows[0].cells if year_from_text(c.text)]
        mo = month_from_text(mid[0]) if mid else month_from_text(title)
        yr = year_from_text(title)
        if not (mo and yr):
            continue
        cells = {}
        for row in t.rows[2:]:
            seen = set()
            for c in row.cells:
                if id(c._tc) in seen:  # cellules fusionnées
                    continue
                seen.add(id(c._tc))
                r = parse_cell(c.text)
                if r:
                    cells[r[0]] = r[1]
        months.append((yr, mo, cells))
    if not months:
        raise RuntimeError("Aucun calendrier trouvé dans le document")
    if not main_month:
        yr, mo, _ = months[-1]
        main_month = f"{yr}-{mo:02d}"

    days = {}
    for yr, mo, cells in months:
        is_main = f"{yr}-{mo:02d}" == main_month
        ndays = calendar.monthrange(yr, mo)[1]
        for d in range(1, ndays + 1):
            e = cells.get(d)
            key = date(yr, mo, d).isoformat()
            if e is not None:
                days[key] = [e]
            elif is_main:
                days[key] = []
    return main_month, days


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--received", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--main-month")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    mm, days = parse(a.file, a.main_month)
    save_extraction(a.out, "suzanne", a.received, a.source, days)
    n = sum(1 for v in days.values() if v and v[0]["type"] == "creche")
    print(f"{a.file}: mois principal {mm}, {len(days)} jours couverts, {n} jours de crèche")


if __name__ == "__main__":
    main()
