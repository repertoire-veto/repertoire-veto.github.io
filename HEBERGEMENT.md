# Mettre le site en ligne avec fraîcheur automatique

Ce guide met le site en ligne **gratuitement** et le fait se **remettre à jour tout seul** chaque
semaine, sans que ton ordinateur soit allumé. Tout se passe sur GitHub (le service qui héberge le
code et exécute l'automate). Aucune ligne de commande n'est nécessaire.

Résultat : une adresse web stable du type `https://TON-COMPTE.github.io/anmv/` que tu peux partager,
et qui affiche toujours les dernières données publiées par l'ANMV.

---

## Étapes (une seule fois, ~10 minutes)

### 1. Créer un compte GitHub
Va sur <https://github.com> → **Sign up**. Compte gratuit, un e-mail suffit.

### 2. Installer GitHub Desktop (interface graphique, sans commande)
Télécharge <https://desktop.github.com> → installe → connecte-toi avec ton compte.

### 3. Publier ce projet
- Dans GitHub Desktop : menu **File ▸ Add Local Repository**.
- Choisis le dossier **`anmv-mcp`** (celui qui contient ce fichier). Il est déjà prêt (dépôt
  initialisé, premier enregistrement fait).
- Clique **Publish repository**. Tu peux le laisser **privé** (« Keep this code private ») : le
  *code* reste privé, mais le *site publié* sera accessible par son lien.
- Nomme-le par exemple **`anmv`** et valide.

### 4. Activer la publication du site
- Ouvre le dépôt sur le site web : dans GitHub Desktop, **Repository ▸ View on GitHub**.
- Onglet **Settings** (Réglages) ▸ menu de gauche **Pages**.
- Sous **Build and deployment**, champ **Source** : choisis **GitHub Actions**. C'est tout, rien à
  enregistrer d'autre.

### 5. Lancer la première publication
- Onglet **Actions** ▸ à gauche « Rafraîchir et publier le site ANMV » ▸ bouton **Run workflow** ▸
  **Run workflow**.
- Attends 3–5 minutes (il télécharge les données ANMV, reconstruit le site, le publie).
- Quand la coche est verte, l'adresse du site s'affiche dans **Settings ▸ Pages** (« Your site is
  live at… »). C'est le lien à partager.

---

## Ensuite : c'est automatique

- **Chaque mercredi**, l'automate récupère les dernières données ANMV, régénère le site et le
  republie. L'ANMV publie généralement le mardi ; le mercredi laisse le temps.
- **Forcer une mise à jour** à tout moment : onglet **Actions ▸ Run workflow** (comme à l'étape 5).
- Rien à installer ni à maintenir sur ton ordinateur.

## Bon à savoir

- **Coût** : gratuit (GitHub Actions + Pages pour dépôts publics, et quota largement suffisant en
  privé).
- **Confidentialité** : ce sont des données publiques (licence CC-BY de l'ANMV). Le site ne
  collecte rien sur ses visiteurs.
- **Autre hébergeur** : si tu préfères une mise en ligne immédiate sans compte, tu peux toujours
  glisser le dossier `site/dist/` sur <https://app.netlify.com/drop> — mais cette voie n'a pas la
  mise à jour automatique.

## Si quelque chose bloque

- La publication échoue à l'étape 5 avec une erreur *Pages* → vérifie que **Settings ▸ Pages ▸
  Source** est bien réglé sur **GitHub Actions** (étape 4), puis relance *Run workflow*.
- Le détail d'une exécution est visible dans l'onglet **Actions** (clique sur l'exécution puis sur
  l'étape en rouge pour lire le message).

---

## Pour mémoire (usage local, facultatif)

Regénérer le site sur ta machine sans passer par GitHub :

```bash
python refresh.py        # récupère les données si plus récentes, régénère site/dist/
```

Le dossier `site/dist/` est alors prêt à héberger. (Nécessite les dépendances installées :
`uv pip install -e .`.)
