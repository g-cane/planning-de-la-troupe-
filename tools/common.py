"""Outils partagés par les parseurs de plannings.

Format d'« extraction » (JSON, jamais commité en clair) :

{
  "person":   "gregoire" | "camille" | "suzanne",
  "received": "2026-11-11T14:16:27Z",   # date du mail : sert à « le plus récent fait foi »
  "source":   "Décembre 2026 Suzanne.docx (mail du 11/11/2026)",
  "days": {
    "2026-12-01": [ <entrée>, ... ],     # liste vide = explicitement rien ce jour-là
    ...
  }
}

Seuls les jours présents dans "days" sont couverts par l'extraction : un jour absent
signifie « ce document ne dit rien sur ce jour » (il ne remplace pas une source plus ancienne).

Entrée :
{
  "type":   "rea" | "bloc" | "garde" | "astreinte" | "consult" | "radio" | "soins"
            | "cours" | "conge" | "repos" | "creche" | "ferme" | "autre",
  "label":  "Bloc 2",                  # texte principal affiché
  "period": "jour" | "matin" | "apres-midi" | "nuit" | "24h",   # optionnel
  "start":  "08:30", "end": "17:00",   # optionnels (crèche)
  "note":   "avec AC",                 # optionnel
}
"""
from __future__ import annotations

import json
import re
from datetime import date

MOIS = {
    "janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5,
    "juin": 6, "juillet": 7, "aout": 8, "août": 8, "septembre": 9, "octobre": 10,
    "novembre": 11, "decembre": 12, "décembre": 12,
}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def month_from_text(text: str) -> int | None:
    t = text.lower()
    for name, num in MOIS.items():
        if re.search(rf"\b{name}\b", t):
            return num
    return None


def year_from_text(text: str) -> int | None:
    m = re.search(r"\b(20\d\d)\b", text)
    return int(m.group(1)) if m else None


def iso(d: date) -> str:
    return d.isoformat()


def save_extraction(path: str, person: str, received: str, source: str, days: dict) -> None:
    data = {"person": person, "received": received, "source": source,
            "days": dict(sorted(days.items()))}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def easter(year: int) -> date:
    """Dimanche de Pâques (algorithme de Meeus/Jones/Butcher, calendrier grégorien)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def jours_feries(year: int) -> set[date]:
    """Jours fériés nationaux français."""
    from datetime import timedelta
    p = easter(year)
    return {date(year, 1, 1), p + timedelta(days=1), date(year, 5, 1), date(year, 5, 8),
            p + timedelta(days=39), p + timedelta(days=50), date(year, 7, 14), date(year, 8, 15),
            date(year, 11, 1), date(year, 11, 11), date(year, 12, 25)}


def day_kind(d: date) -> str:
    """'semaine', 'samedi' ou 'dimanche' (dimanche ou jour férié)."""
    if d.weekday() == 6 or d in jours_feries(d.year):
        return "dimanche"
    return "samedi" if d.weekday() == 5 else "semaine"
