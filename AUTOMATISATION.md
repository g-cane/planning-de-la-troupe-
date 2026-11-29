# Mise à jour hebdomadaire des plannings (procédure pour Claude)

Ce fichier est lu par la **tâche planifiée Claude** qui tourne chaque dimanche entre 4 h et 6 h
(heure de Paris). Il décrit exactement quoi chercher dans la boîte Gmail de Grégoire, comment
l'extraire et comment publier les données **chiffrées**.

Les adresses e-mail et noms propres (`<EXPEDITEUR_NAR>`, `<EMAIL_CAMILLE>`, `<EMAIL_CRECHE>`,
nom de famille de Camille) ne figurent **pas** dans ce dépôt public : ils sont donnés dans le
prompt privé de la tâche planifiée.

> ⚠️ Le dépôt est PUBLIC. Ne jamais commiter de données en clair : ni PDF, ni docx, ni image,
> ni fichier d'extraction JSON. Tout le travail intermédiaire se fait dans un dossier
> temporaire hors du dépôt (`$WORK`, par exemple `/tmp/troupe`). Seuls `data/**.enc.json` et
> `data/manifest.json` sont commités.

## 0. Préparation

```bash
WORK=/tmp/troupe && rm -rf $WORK && mkdir -p $WORK/src $WORK/ext
pip install -q -r tools/requirements.txt   # pdfplumber, python-docx, cryptography
```

Fenêtre de recherche : **les 6 derniers mois** de mails (`newer_than:180d`). On reconstruit
toutes les personnes / tous les mois à partir de ces mails ; `build_data.py` ne réécrit que les
mois à partir du mois précédent, les mois plus anciens restent figés.

Pour chaque source, noter la **date du mail** (champ `date` de Gmail, ISO UTC) : elle sert de
`--received` et implémente la règle « le document le plus récent fait foi ».

## 1. Grégoire — planning NAR (initiales **GCA**)

* Recherche : `from:<EXPEDITEUR_NAR> subject:planning has:attachment newer_than:180d`.
* Pièce jointe : `planning <Mois> <Année>.pdf` (parfois `.doc`). S'il y a plusieurs versions
  du même mois (corrections, « v2 », renvois), les traiter toutes : la plus récente gagne.
* **Attention : `GC` et `GCA` sont deux personnes différentes.** Seul `GCA` = Grégoire.
* Extraction :
  ```bash
  python3 tools/parse_nar.py "$WORK/src/planning Décembre 2026.pdf" --initials GCA --person gregoire \
    --received 2026-10-31T10:25:29Z --source "planning Décembre 2026.pdf (planning NAR, mail du 31/10/2026)" \
    -o $WORK/ext/g_2026-12.json
  ```
  Le script ajoute lui-même les horaires (tableau `HORAIRES_JOUR` de `parse_nar.py`, d'après
  le document des postes TMC de l'unité), traite samedis, dimanches et fériés, et met un repos de
  sécurité le lendemain d'une garde.
  Le script lève une erreur si la mise en page est inattendue : dans ce cas lire le PDF
  (`pdftotext -layout`) et écrire l'extraction à la main au format décrit dans `tools/common.py`.
* Si le corps d'un mail du responsable du planning (ou un échange de garde) annonce une **modification** concernant
  GCA, créer une petite extraction de correction ne contenant que les jours concernés.

## 2. Camille — planning d'anesthésie pédiatrique (initiales **CC**)

* Recherche : `from:<EMAIL_CAMILLE> has:attachment newer_than:180d` — Camille transfère les
  plannings de son service (sujet type « Planning mis au propre »).
* Le PDF est un **scan** (pas de texte) : le convertir en images (`pdftoppm -r 220 -png`),
  le **tourner de −90°** (`PIL.Image.rotate(-90, expand=True)`), le découper en 4 morceaux
  (moitié haute/basse × gauche/droite) et les lire visuellement. Une page = une quinzaine
  (2 semaines).
* Colonnes : Blocs opératoires 1–6 · Radio · Soins · MPO · Consult. CS1 / CS2 · Neuro Chir ·
  Cours, Mission, Recherche, FC · Absences (CA-RT, RS, Maladie) · Garde Péd. · Gardes Ext.
  Chaque jour de semaine a deux lignes : **M** (matin) et **AM** (après-midi). Une case qui
  s'étend sur deux colonnes de bloc (ex. « CC » centré sur 2-3) → `Bloc 2/3`.
  Week-end : « Garde jour / Astreinte jour / Garde nuit / Astreinte nuit » avec des **noms**
  (le NOM de Camille, donné dans le prompt de la tâche).
* Correspondance (types de `tools/common.py`) :

  | Case                         | Entrée JSON                                                     |
  |------------------------------|-----------------------------------------------------------------|
  | Bloc n, ligne M              | `{"type":"bloc","label":"Bloc n","period":"matin"}`             |
  | Bloc n, lignes M et AM       | `{"type":"bloc","label":"Bloc n","period":"jour"}`              |
  | Radio / Soins / MPO          | `radio` / `soins` (label « Soins » ou « MPO »)                  |
  | CS1, CS2                     | `{"type":"consult","label":"Consultation (CS1)"}`               |
  | Neuro Chir                   | `{"type":"bloc","label":"Neurochirurgie"}`                      |
  | Cours, Mission…              | `{"type":"cours","label":"Cours / mission / FC"}` (+ `note`)    |
  | CA-RT                        | `{"type":"conge","label":"Congé (CA / RTT)","period":"jour"}`   |
  | RS                           | `{"type":"repos","label":"Repos de sécurité","period":"jour"}`  |
  | Maladie                      | `{"type":"absent","label":"Maladie","period":"jour"}`           |
  | Garde Péd. (semaine)         | `{"type":"garde","label":"Garde pédiatrique","period":"nuit"}`  |
  | Gardes Ext.                  | `{"type":"garde","label":"Garde extérieure"}`                   |
  | Week-end garde jour (+ nuit) | `garde`, period `jour` / `nuit` / `24h`                         |
  | Week-end astreinte jour+nuit | `{"type":"astreinte","label":"Astreinte (jour + nuit)","period":"24h"}` |

* **Horaires** (document « Lire le planning » du service) : M = 08:30–13:30, AM = 13:30–18:30,
  journée = 08:30–18:30 ; Garde Péd. = 18:30 → 08:30 ; week-end/férié : garde jour et astreinte
  jour 08:30–18:30, garde nuit et astreinte nuit 18:30 → 08:30 (jour + nuit = 08:30 → 08:30, period
  `24h`). Mettre `start`/`end` sur chaque entrée (sauf congé, repos, maladie).
* Écrire **tous** les jours couverts par la quinzaine (liste vide si CC n'apparaît pas), dans
  `$WORK/ext/c_<AAAA-MM-JJ du 1er jour>.json`, avec `"received"` = date du mail de Camille.
  Bien vérifier CC vs CB vs CS (lettres proches sur le scan) en zoomant.

## 3. Suzanne — crèche (`<EMAIL_CRECHE>`)

* Plannings mensuels : pièces jointes `.docx` nommées « `<Mois> <Année> Suzanne.docx` »,
  envoyées en général **par Grégoire ou Camille à la crèche** (dossier Envoyés), parfois par la
  crèche. Recherche :
  `Suzanne (filename:docx OR filename:pdf) newer_than:180d` et
  `(to:<EMAIL_CRECHE> OR from:<EMAIL_CRECHE>) newer_than:180d`.
  Les sujets varient (« Planning septembre Suzanne », « Re: Vacances de Noël… », etc.) : se
  fier au **nom de la pièce jointe**.
* Extraction :
  ```bash
  python3 tools/parse_creche.py "$WORK/src/Décembre 2026 Suzanne.docx" \
    --received 2026-11-11T14:16:27Z --source "Décembre 2026 Suzanne.docx (mail du 11/11/2026)" \
    -o $WORK/ext/s_2026-12.json
  ```
  Le mois principal couvre tous ses jours (case vide = pas de crèche) ; les autres mois du
  document ne comptent que pour les cases remplies (modifications).
* **Corrections dans le corps des mails** (très fréquentes) : lire tous les mails échangés
  avec la crèche. Exemples : « Mercredi 23 septembre Suzanne devrait être à la crèche de 8h30
  à 17h », « plutôt 13h-16h30 au lieu de 9h-13h », « absence Suzanne ce jour et demain ».
  Pour chacune, écrire une extraction `s_corr_<n>.json` ne contenant que les jours modifiés,
  avec `"received"` = date du mail. Types : `creche` (start/end), `conge`, `absent`, `ferme`.
  Une réponse de la crèche qui précise un horaire (« 8h-18h30 ? » → « Oui ») compte aussi.

## 4. Fusion, chiffrement, contrôle

```bash
python3 tools/build_data.py $WORK/ext --dry-run   # contrôle : nb de jours par personne et par mois
python3 tools/build_data.py $WORK/ext             # écrit data/<personne>/<AAAA-MM>.enc.json
```

Contrôles avant commit :
* `git status` ne doit montrer que des fichiers sous `data/` (jamais de .pdf/.docx/.png/.json en clair) ;
* les mois en cours et à venir doivent être présents pour chaque personne dont un planning existe ;
* en cas de doute sur une lecture (scan illisible, format nouveau), le signaler dans le
  message de commit et dans le résumé final plutôt que d'inventer.

## 5. Publication

```bash
git add data/
git commit -m "Données : mise à jour hebdomadaire du <date>"
git push origin main
```

Résumé final (court) : sources trouvées par personne, mois mis à jour, anomalies éventuelles.
