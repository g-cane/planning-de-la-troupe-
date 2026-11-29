# Planning de la troupe

Qui est où, chaque jour : **Grégoire** (Neuro-Anesthésie-Réanimation), **Camille**
(anesthésie pédiatrique) et **Suzanne** (crèche). Vues jour, semaine et mois. L'application
s'installe sur un téléphone (« Ajouter à l'écran d'accueil ») et marche hors-ligne avec les
dernières données vues.

## Comment ça marche

```
Gmail ──(tous les dimanches ~5 h, tâche Claude planifiée)──► extraction (PDF, docx, scans, mails)
      ──► fusion « le plus récent fait foi » ──► chiffrement ──► data/*.enc.json ──► GitHub Pages
```

* **Sources** : PDF mensuel du planning NAR (GCA), « Planning mis au propre » de l'anesthésie
  pédiatrique transféré par Camille (CC), fichiers « `<Mois> <Année> Suzanne.docx` » et mails
  de correction échangés avec la crèche. Détails : [`AUTOMATISATION.md`](AUTOMATISATION.md).
* **Confidentialité** : le dépôt est public, mais les plannings y sont chiffrés
  (AES-256-GCM, clé enveloppée en RSA-OAEP-3072 ; clé privée protégée par le mot de passe via
  PBKDF2-SHA256, 600 000 itérations). Sans le mot de passe on ne voit que des octets aléatoires
  et la liste des mois disponibles. La tâche hebdomadaire n'a besoin que de la clé **publique**.
* Le mot de passe n'est pas sensible à la casse.

## Outils

| Script | Rôle |
|---|---|
| `tools/parse_nar.py` | PDF/.doc du planning NAR → jours où apparaît `GCA` |
| `tools/parse_creche.py` | `.docx` de la crèche → horaires d'arrivée/départ |
| `tools/build_data.py` | fusionne les extractions, chiffre, écrit `data/` |
| `tools/crypto_tool.py` | `passwd` (changer le mot de passe), `decrypt` (debug) |

Changer le mot de passe : `python3 tools/crypto_tool.py passwd`, puis commiter
`crypto/keys.json`. Les appareils déjà déverrouillés gardent l'accès (la paire de clés RSA ne
change pas) ; pour révoquer un appareil il faut régénérer les clés et rechiffrer les données.
