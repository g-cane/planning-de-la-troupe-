#!/usr/bin/env python3
"""Fusionne les extractions et publie les données chiffrées dans data/.

Règle « le plus récent fait foi » : pour chaque personne et chaque date, on retient
l'extraction de date de réception ("received") la plus récente qui couvre cette date.

Sorties :
    data/<personne>/<AAAA-MM>.enc.json   (chiffré, voir crypto_tool.py)
    data/manifest.json                    (en clair : liste des mois disponibles, date de MAJ)

Seuls les mois >= --from-month (défaut : mois précédent) sont (ré)écrits : les mois passés
restent figés, ce qui évite de les écraser si de vieux mails ne sont plus retrouvés.

Usage :
    python3 tools/build_data.py EXTRACTIONS_DIR [--from-month 2026-11] [--dry-run]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
from crypto_tool import ROOT, encrypt_json, public_key  # noqa: E402

PERSONS = ("gregoire", "camille", "suzanne")
TYPES = {"rea", "bloc", "garde", "astreinte", "consult", "radio", "soins", "cours", "conge",
         "repos", "creche", "ferme", "absent", "autre"}
PERIODS = {"jour", "matin", "apres-midi", "nuit", "24h"}


def validate(ext: dict, path: str):
    assert ext.get("person") in PERSONS, f"{path}: person invalide"
    datetime.fromisoformat(ext["received"].replace("Z", "+00:00"))
    assert ext.get("source"), f"{path}: source manquante"
    for d, entries in ext["days"].items():
        date.fromisoformat(d)
        assert isinstance(entries, list), f"{path} {d}: liste attendue"
        for e in entries:
            assert e.get("type") in TYPES, f"{path} {d}: type invalide {e.get('type')}"
            assert e.get("label"), f"{path} {d}: label manquant"
            assert e.get("period", "jour") in PERIODS, f"{path} {d}: period invalide"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("extractions")
    ap.add_argument("--from-month")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    today = date.today()
    prev = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
    from_month = a.from_month or prev.strftime("%Y-%m")

    exts = []
    for p in sorted(glob.glob(os.path.join(a.extractions, "*.json"))):
        with open(p, encoding="utf-8") as f:
            e = json.load(f)
        validate(e, p)
        exts.append(e)
    if not exts:
        sys.exit("Aucune extraction trouvée.")

    # person -> date -> (received, entries, source)
    best = defaultdict(dict)
    for e in exts:
        for d, entries in e["days"].items():
            cur = best[e["person"]].get(d)
            if cur is None or e["received"] >= cur[0]:
                best[e["person"]][d] = (e["received"], entries, e["source"])

    months = defaultdict(lambda: defaultdict(dict))
    for person, days in best.items():
        for d, (rec, entries, src) in sorted(days.items()):
            months[person][d[:7]][d] = {"e": entries, "src": src, "rec": rec}

    manifest_path = os.path.join(ROOT, "data", "manifest.json")
    manifest = {"months": {p: [] for p in PERSONS}}
    if os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)

    pub = public_key()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    written = []
    for person, by_month in sorted(months.items()):
        for month, days in sorted(by_month.items()):
            n = sum(1 for v in days.values() if v["e"])
            print(f"  {person:9s} {month}: {len(days):2d} jours couverts, {n:2d} avec activité"
                  + ("" if month >= from_month else "  (mois passé : non réécrit)"))
            if month < from_month or a.dry_run:
                continue
            out = os.path.join(ROOT, "data", person, f"{month}.enc.json")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            blob = encrypt_json({"person": person, "month": month, "generated": now, "days": days}, pub)
            with open(out, "w", encoding="utf-8") as f:
                json.dump(blob, f)
            written.append(out)
            lst = manifest["months"].setdefault(person, [])
            if month not in lst:
                lst.append(month)
                lst.sort()
    if not a.dry_run:
        manifest["updated"] = now
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=1)
    print(f"{len(written)} fichier(s) chiffré(s) écrit(s).")


if __name__ == "__main__":
    main()
