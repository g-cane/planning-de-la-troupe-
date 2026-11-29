# Planning de la troupe

Application web statique (GitHub Pages) qui affiche les postes de Grégoire (NAR, initiales GCA),
de Camille (anesthésie pédiatrique, initiales CC) et les horaires de crèche de Suzanne.

- Le dépôt est **public** : les données sont chiffrées (`tools/crypto_tool.py`). Ne jamais
  commiter de planning, d'extraction JSON ou de pièce jointe en clair.
- Mise à jour hebdomadaire depuis Gmail : suivre `AUTOMATISATION.md`.
- Front : `index.html`, `app.js`, `style.css`, `sw.js` (vanilla JS, aucune dépendance).
