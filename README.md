# anmv-mcp — serveur MCP « médicament vétérinaire » (base ANMV)

Serveur [MCP](https://modelcontextprotocol.io) local, en Python, qui expose la **base publique des
médicaments vétérinaires autorisés en France** (ANMV / Anses) sous forme d'outils interrogeables en
langage naturel depuis Claude Code, Claude Desktop ou tout autre client MCP.

Pensé pour la consultation **canine / féline** : rechercher une spécialité par molécule et espèce,
vérifier une autorisation, lister des alternatives même-molécule, lire une rubrique de RCP.

## Attribution des données

Données : **« Base de données publique des médicaments vétérinaires autorisés en France »**,
publiée par l'**ANMV / Anses** sur data.gouv.fr, sous licence **Creative Commons Attribution
(CC-BY)**. Chaque réponse d'outil embarque cette attribution et la date d'extraction des données.

- Jeu de données : <https://www.data.gouv.fr/datasets/base-de-donnees-publique-des-medicaments-veterinaires-autorises-en-france-1>
- Source faisant foi (référentiel officiel des RCP) : **IRCP** — <https://www.ircp.anmv.anses.fr>

## Garanties (sécurité clinique)

- **Aucune valeur inventée** : un champ absent de la source est renvoyé `null`.
- **Aucune posologie reformulée** : les rubriques de RCP sont renvoyées en **extraction littérale**,
  avec le titre de la rubrique d'origine.
- **Traçabilité** : chaque réponse porte un bloc `source` (attribution + date d'extraction + lien RCP).
- **Fraîcheur** : au-delà de 30 jours, un `avertissement_fraicheur` renvoie vers l'IRCP.
- **Statut d'AMM affiché** : une AMM non en vigueur est signalée en tête de fiche.

> ⚠️ **Périmètre des données.** Le jeu public ne contient que les **AMM en vigueur**. Le serveur ne
> peut donc pas affirmer qu'une spécialité est « suspendue » ou « retirée » : une spécialité absente
> est signalée comme *absente de la base des AMM en vigueur*, sans conclusion, avec renvoi à l'IRCP.
>
> Cet outil **assiste** la décision ; il ne la remplace pas. La cascade et la prescription relèvent
> du vétérinaire.

## Installation

Prérequis : Python 3.12 et [`uv`](https://docs.astral.sh/uv/).

```bash
cd anmv-mcp
uv venv --python 3.12
uv pip install -e .
```

Construire la base (télécharge l'archive V2 depuis data.gouv, ~3,5 Mo, puis ingère) :

```bash
uv run python -c "from anmv_mcp.ingest import rebuild; import json; print(json.dumps(rebuild(force=True)['diff'], indent=2, ensure_ascii=False))"
```

La base et le cache sont stockés dans `~/.local/share/anmv-mcp/` (surchargeable par la variable
d'environnement `ANMV_MCP_DATA_DIR`). Le serveur démarre même sans base : les outils invitent alors
à lancer `mettre_a_jour_base`.

## Branchement au client

### Claude Code

```bash
claude mcp add --transport stdio --scope user anmv -- uv --directory /chemin/vers/anmv-mcp run anmv-mcp
claude mcp list        # doit afficher « anmv » connecté
```

Dans une session, `/mcp` affiche le détail et la liste des outils.

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "anmv": {
      "command": "uv",
      "args": ["--directory", "/chemin/vers/anmv-mcp", "run", "anmv-mcp"]
    }
  }
}
```

## Outils exposés

| Outil | Rôle |
|---|---|
| `chercher_medicament` | Recherche multicritère (nom, substance, espèce, forme, voie, titulaire). |
| `fiche_medicament` | Fiche complète d'une spécialité (composition, espèces, présentations, GTIN, statut). |
| `medicaments_par_substance` | Toutes les spécialités contenant une molécule (« quoi prescrire à la place »). |
| `etat_base` | Millésime des données, volumétrie, date d'ingestion (sans réseau). |
| `mettre_a_jour_base` | Vérifie et réingère si la ressource distante est plus récente. |

_À venir (étapes suivantes) : `alternatives`, `verifier_espece`, `rcp_rubrique`,_
_`conditions_prescription_delivrance`, `temps_attente`._

## Développement

```bash
uv run pytest        # tests
uv run ruff check .  # lint
```

## Licence

Code : MIT. Données : CC-BY ANMV/Anses (voir *Attribution* ci-dessus).
