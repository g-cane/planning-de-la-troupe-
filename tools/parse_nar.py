#!/usr/bin/env python3
"""Parseur du planning mensuel de Neuro-Anesthésie-Réanimation (envoyé par le responsable du planning).

Entrée : le PDF (« Print to PDF » de Word) ou le .doc/.docx d'origine (converti en PDF
via LibreOffice). Le tableau a 10 colonnes :
    Réa 1 | Réa 2 | Réa 3 | Bloc 1 | Bloc 2 | Bloc 3 | Rx | Consult | Garde | Astreinte
Chaque case contient des initiales. Conventions :
    "A / B"     -> A le matin, B l'après-midi
    "A-B / C"   -> A et B le matin, C l'après-midi
    "-0-"       -> poste fermé
    "A ou B"    -> incertain

Usage :
    python3 tools/parse_nar.py planning.pdf --initials GCA --person gregoire \
        --received 2026-10-31T10:25:29Z --source "planning Décembre 2026.pdf" -o out.json
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, timedelta

import pdfplumber

sys.path.insert(0, os.path.dirname(__file__))
from common import JOURS, day_kind, month_from_text, save_extraction, year_from_text  # noqa: E402

COLUMNS = [
    ("rea", "Réa 1"), ("rea", "Réa 2"), ("rea", "Réa 3"),
    ("bloc", "Bloc 1"), ("bloc", "Bloc 2"), ("bloc", "Bloc 3"),
    ("radio", "Rx"), ("consult", "Consult"), ("garde", "Garde"), ("astreinte", "Astreinte"),
]


def to_pdf(path: str) -> str:
    if path.lower().endswith(".pdf"):
        return path
    out = tempfile.mkdtemp()
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", out, path],
                   check=True, capture_output=True, timeout=180)
    pdf = os.path.join(out, os.path.splitext(os.path.basename(path))[0] + ".pdf")
    if not os.path.exists(pdf):
        raise RuntimeError(f"Conversion PDF échouée pour {path}")
    return pdf


def mid(w):
    return (w["x0"] + w["x1"]) / 2


def header_centers(words, first_row_top):
    """Centres x des 10 colonnes, déduits des mots d'en-tête au-dessus de la 1re ligne."""
    hdr = [w for w in words if w["top"] < first_row_top - 2]
    centers = {}
    # Réa n / Bloc n : le chiffre est souvent un mot séparé
    for kind in ("Réa", "Bloc"):
        for w in hdr:
            m = re.fullmatch(rf"{kind}\s*(\d)?", w["text"])
            if not m:
                continue
            num = m.group(1)
            x1 = w["x1"]
            if not num:
                nxt = [v for v in hdr if abs(v["top"] - w["top"]) < 3 and 0 <= v["x0"] - w["x1"] < 8
                       and re.fullmatch(r"\d", v["text"])]
                if not nxt:
                    continue
                num, x1 = nxt[0]["text"], nxt[0]["x1"]
            centers[f"{kind} {num}"] = (w["x0"] + x1) / 2
    for label, pat in (("Rx", r"Rx"), ("Consult", r"Cons(ult)?"), ("Garde", r"Gard(e)?"),
                       ("Astreinte", r"Astreinte")):
        cands = [w for w in hdr if re.fullmatch(pat, w["text"])]
        if cands:
            centers[label] = mid(cands[0])
    missing = [lbl for _, lbl in COLUMNS if lbl not in centers]
    if missing:
        raise RuntimeError(f"Colonnes introuvables dans l'en-tête : {missing}")
    return centers


def data_centers(words, day_words):
    """Centres x des colonnes déduits des lignes de semaine complètes (10 cases remplies).

    Plus robuste que l'en-tête, qui est souvent mal mis en page après conversion .doc -> PDF.
    """
    samples = []
    for dw in day_words:
        band = sorted([w for w in words if abs(w["top"] - dw["top"]) < 5 and w["x0"] > dw["x1"] + 15],
                      key=lambda w: w["x0"])
        cells, cur = [], []
        for w in band:
            if cur and w["x0"] - cur[-1]["x1"] > 8:
                cells.append(cur)
                cur = []
            cur.append(w)
        if cur:
            cells.append(cur)
        if len(cells) == len(COLUMNS):
            samples.append([(c[0]["x0"] + c[-1]["x1"]) / 2 for c in cells])
    if len(samples) < 3:
        return None
    return {lbl: sum(s[i] for s in samples) / len(samples) for i, (_, lbl) in enumerate(COLUMNS)}


def parse_cell(text: str, initials: str):
    """Renvoie (période, note) si `initials` apparaît dans la case, sinon None."""
    text = text.strip()
    if not text or text == "-0-":
        return None
    uncertain = " ou " in f" {text} "
    parts = [p.strip() for p in text.split("/")]

    def who(part):
        return [t for t in re.split(r"[\s\-]+|\bou\b", part) if t]

    if len(parts) >= 2:
        am, pm = who(parts[0]), who(parts[1])
        in_am, in_pm = initials in am, initials in pm
        if not (in_am or in_pm):
            return None
        period = "jour" if in_am and in_pm else ("matin" if in_am else "apres-midi")
        others = sorted({x for x in am + pm if x != initials and x != "0"})
    else:
        people = who(parts[0])
        if initials not in people:
            return None
        period = "jour"
        others = sorted({x for x in people if x != initials and x != "0"})
    note = []
    if others:
        note.append("avec " + ", ".join(others))
    if uncertain:
        note.append(f"incertain : « {text} »")
    return period, "; ".join(note)


def parse(path: str, initials: str):
    pdf = pdfplumber.open(to_pdf(path))
    page = pdf.pages[0]
    words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
    full = " ".join(w["text"] for w in words[:40])
    month, year = month_from_text(full), year_from_text(full)
    if not month or not year:
        raise RuntimeError("Mois/année introuvables dans l'en-tête")

    # Lignes : un mot = nom de jour en début de ligne (x petit), suivi du numéro
    day_words = [w for w in words if w["text"].lower() in JOURS and w["x0"] < 60]
    if not day_words:
        raise RuntimeError("Aucune ligne de jour trouvée")
    centers = data_centers(words, day_words)
    if centers is None:
        centers = header_centers(words, min(w["top"] for w in day_words))
    col_x = [(kind, lbl, centers[lbl]) for kind, lbl in COLUMNS]
    xs = [c for _, _, c in col_x]
    if xs != sorted(xs):
        raise RuntimeError(f"Colonnes dans un ordre inattendu : {centers}")
    first_col_left = min(c for _, _, c in col_x) - 25

    rows = []
    for dw in sorted(day_words, key=lambda w: w["top"]):
        num = [w for w in words if abs(w["top"] - dw["top"]) < 4 and w["x0"] > dw["x1"]
               and w["x0"] - dw["x1"] < 15 and w["text"].isdigit()]
        if not num:
            continue
        rows.append((dw, int(num[0]["text"])))

    # Dates : la 1re ligne peut appartenir au mois précédent, les dernières au suivant
    first_day = rows[0][1]
    d0 = date(year, month, 1)
    if first_day > 20:
        d0 = (d0 - timedelta(days=1)).replace(day=first_day)
    else:
        d0 = d0.replace(day=first_day)

    result = {}
    cur = d0
    for i, (dw, num) in enumerate(rows):
        if i > 0:
            cur = cur + timedelta(days=1)
            if cur.day != num:  # saut éventuel (ligne manquante)
                while cur.day != num:
                    cur += timedelta(days=1)
        if JOURS[cur.weekday()] != dw["text"].lower():
            raise RuntimeError(f"Incohérence jour/date : {dw['text']} {num} -> {cur}")
        top = dw["top"]
        nxt_top = rows[i + 1][0]["top"] if i + 1 < len(rows) else top + 14
        band = [w for w in words if top - 4 <= w["top"] < min(nxt_top - 2, top + 12)
                and w["x0"] > first_col_left]
        cells = {lbl: [] for _, lbl, _ in col_x}
        for w in sorted(band, key=lambda w: w["x0"]):
            kind, lbl, _ = min(col_x, key=lambda c: abs(c[2] - mid(w)))
            cells[lbl].append(w["text"])
        entries = []
        for kind, lbl, _ in col_x:
            txt = " ".join(cells[lbl])
            hit = parse_cell(txt, initials)
            if hit:
                period, note = hit
                e = {"type": kind, "label": lbl, "period": period}
                if kind == "garde":
                    e["period"] = "24h"
                if note:
                    e["note"] = note
                entries.append(e)
        result[cur.isoformat()] = entries
    return add_hours(result)


# Horaires des postes (document « Postes de l'unité en temps médical continu », Chronos nov. 2026)
#   clé -> (matin, après-midi, journée)
HORAIRES_JOUR = {
    "Réa 1": (("08:30", "13:30"), ("13:30", "18:30"), ("08:30", "18:30")),
    "Réa 2": (("08:30", "13:30"), ("13:30", "17:30"), ("08:30", "17:30")),
    "Réa 3": (("08:30", "15:00"), ("08:30", "15:00"), ("08:30", "15:00")),
    "Bloc 1": (("07:30", "13:00"), ("13:00", "18:30"), ("07:30", "18:30")),
    "Bloc 2": (("07:30", "13:00"), ("13:00", "18:30"), ("07:30", "18:30")),
    "Bloc 3": (("07:30", "13:30"), ("07:30", "13:30"), ("07:30", "13:30")),
    "Rx": (("07:30", "13:00"), ("13:30", "18:30"), ("07:30", "18:30")),
}
IDX = {"matin": 0, "apres-midi": 1, "jour": 2}


def add_hours(days: dict) -> dict:
    """Ajoute horaires et libellés lisibles, selon le type de jour (semaine, samedi, dimanche/férié).

    Semaine : garde = poste de jour + garde de nuit 18h30 -> 8h30 ; astreinte = astreinte du soir
    18h30-21h00. Samedi : garde 24 h (Réa 1 le matin + garde d'après-midi + nuit) ; astreinte =
    Bloc 1 du samedi matin 8h30-13h30 + astreinte 14h30-21h00 (la colonne Réa 3 du samedi est ce
    bloc d'astreinte). Dimanche et fériés : garde de jour + nuit 24 h ; astreinte 10h00-17h30 puis
    18h30-21h00. Le lendemain d'une garde : repos de sécurité.
    """
    from datetime import date as _d, timedelta as _td
    out = {}
    for k, entries in days.items():
        kind = day_kind(_d.fromisoformat(k))
        types = {e["type"] for e in entries}
        new = []
        for e in entries:
            e = dict(e)
            lbl, t = e["label"], e["type"]
            if t == "garde":
                if kind == "semaine":
                    e.update(label="Garde de nuit", period="nuit", start="18:30", end="08:30")
                else:
                    e.update(label="Garde 24 h", period="24h", start="08:30", end="08:30")
                    if kind == "samedi":
                        e["note"] = "Réa 1 le matin, puis garde d'après-midi et de nuit"
            elif t == "astreinte":
                if kind == "semaine":
                    e.update(label="Astreinte du soir", period="jour", start="18:30", end="21:00")
                elif kind == "samedi":
                    e.update(label="Astreinte", start="08:30", end="21:00",
                             note="Bloc 1 8h30–13h30 sur place, puis astreinte 14h30–21h00")
                else:
                    e.update(label="Astreinte", start="10:00", end="21:00",
                             note="astreinte de jour 10h00–17h30, puis du soir 18h30–21h00")
            elif kind != "semaine" and t == "rea" and ({"garde", "astreinte"} & types):
                continue  # déjà inclus dans la garde / l'astreinte du week-end
            elif t == "consult":
                if e.get("period") == "matin":
                    e["label"] = "Consultation du matin"
                else:
                    e.update(label="Consultation (CPA)", period="apres-midi", start="14:00", end="17:00")
            elif lbl in HORAIRES_JOUR and kind == "semaine":
                e["start"], e["end"] = HORAIRES_JOUR[lbl][IDX[e.get("period", "jour")]]
                if lbl == "Bloc 3":
                    e["period"] = "matin"
                if lbl == "Rx":
                    e["label"] = "Bloc de neuroradiologie (Rx)"
            elif kind != "semaine" and t in ("rea", "radio"):
                e.update(start="08:30", end="13:30" if t == "rea" else "13:00", period="matin")
            new.append(e)
        out[k] = new
    # repos de sécurité le lendemain d'une garde (si rien d'autre n'est prévu ce jour-là)
    for k, entries in list(out.items()):
        if any(e["type"] == "garde" for e in entries):
            nxt = (_d.fromisoformat(k) + _td(days=1)).isoformat()
            if nxt in out and not out[nxt]:
                out[nxt] = [{"type": "repos", "label": "Repos de sécurité", "period": "jour"}]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--initials", default="GCA")
    ap.add_argument("--person", default="gregoire")
    ap.add_argument("--received", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    days = parse(a.file, a.initials)
    save_extraction(a.out, a.person, a.received, a.source, days)
    n = sum(1 for v in days.values() if v)
    print(f"{a.file}: {len(days)} jours couverts ({min(days)} → {max(days)}), {n} jours avec poste {a.initials}")


if __name__ == "__main__":
    main()
