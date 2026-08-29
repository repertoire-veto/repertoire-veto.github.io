# Note de reconnaissance — jeu de données ANMV (étape 1)

_Établie le 2026-08-29 à partir de l'API data.gouv. Aucun code d'ingestion écrit à ce stade._

Source : « Base de données publique des médicaments vétérinaires autorisés en France », ANMV/Anses,
licence **CC-BY**. Dernière mise à jour des ressources principales : **2026-06-04**.

## 1. Les 14 ressources du jeu de données

| Ressource | Format | Taille réelle | Date | Verdict |
|---|---|---|---|---|
| **Base médicaments (XML V2)** | 7z→XML | 3,5 Mo compressé | **2026-06-04** | ✅ **à utiliser** |
| Description du fichier XML V2 (XSD) | xsd | 21 Ko | 2025-01-17 | ✅ schéma produits |
| Données de Référence (XML V2) | xml | 0,9 Mo | **2025-01-15** | ⚠️ **périmé — à ignorer** |
| Description données référence V2 (XSD) | xsd | 8 Ko | 2025-01-17 | ✅ schéma référence |
| Notice XML V2 | pdf | 227 Ko | 2024-11-19 | 📖 doc |
| Base médicaments (Excel V2) | xls | ? | 2026-06-03 | ❌ hors périmètre |
| Notice Excel V2 | pdf | 0,57 Mo | 2024-11-19 | — |
| Base médicaments (XML V1) | xml | **46,5 Mo** | 2026-06-03 | ❌ ancien schéma, redondant |
| Données Référence V1, XSD V1, notices V1, Excel V1 (6 ressources) | — | — | 2019/2024 | ❌ hérité |

### Le fichier V2 « principal » est une archive 7z
Signature `37 7a bc af`. Décompressée (via `py7zr`), elle contient **deux** fichiers :

- `amm-vet-fr-v2-v.xml` — **53 Mo**, `<medicinal-product-group>` → les **produits** (daté 2026-06-04).
- `amm-vet-fr-v2-d.xml` — **0,9 Mo**, `<donnees-reference-group>` → les **tables de référence**
  (dictionnaires), **daté 2026-06-04 lui aussi**.

> ⚠️ **Piège évité.** Le `-d.xml` n'est *pas* les AMM déchues (contrairement à l'hypothèse du brief) :
> c'est la table de référence, et elle est **plus fraîche** (2026-06-04) que la ressource
> « Données de Référence (XML V2) » téléchargeable séparément (2025-01-15, périmée de 8 mois).
> **→ Ingérer la référence embarquée dans l'archive, jamais la ressource séparée.**

## 2. Contenu réel du fichier « en vigueur »

- **3 212 médicaments.**
- Statuts AMM présents : `4` AMM illimitée (2924), `1` AMM (264), `21` AMM renouvelée (14),
  `3` AMM sous circonstances exceptionnelles (10). **Tous « en vigueur ».**
- Taux de remplissage : num-amm 100 %, voie-administration 100 %, GTIN 100 %, ATCvet 100 %,
  composition 98 %, prod-id (GUID UE) 98 %, perm-id (12 chiffres) 97 %, lien-rcp 89 %.

### Le V1 ne contient rien de plus
Le XML V1 (46,5 Mo) a été vérifié : **exactement les mêmes 3 212 produits, même répartition de
statuts**. Il n'apporte aucune AMM supplémentaire, seulement un schéma plus ancien à labels en clair.
**→ V1 abandonné.**

### ⚠️ Conséquence sur la contrainte #5 (statut suspendue/retirée)
**Le jeu public ne contient QUE les AMM en vigueur.** Aucune AMM suspendue/retirée n'est publiée,
ni en V1 ni en V2. Décision de conception à valider (voir § 5, point A).

## 3. Modèle de données (dérivé des deux XSD)

Le schéma V2 est **normalisé par codes** : chaque champ `term-*` d'un produit est une clé numérique
vers une entrée `source-code → source-desc` de la table de référence.

Dimensions de référence disponibles et leur volumétrie :

| Table | Rôle | Entrées | Remarque |
|---|---|---|---|
| `term-stat-auto` | statut AMM | 17 | codes 1/3/4/21 = en vigueur |
| `term-tit` | titulaire | 647 | |
| `term-fp` | forme pharmaceutique | 285 | |
| `term-esp` | espèce | **2 328** | ⚠️ très bruité : Chat/Chatte, Chien/Chienne, Canin… → synonymes obligatoires |
| `term-sa` | substance active | (Méloxicam = code 1314) | ⚠️ sels/DCI non normalisés |
| `term-va` | voie d'administration | | |
| `term-cd` | condition de délivrance | 21 | Liste I/II, ordonnance, stupéfiant… |
| `term-denr` | denrée (temps d'attente) | 14 | muscle, lait, œufs… |
| `term-unite` | unité | 67 | mg, mL, UI + unités immuno |
| `term-titre` | **titre de rubrique RCP** | **133** | 2 numérotations (chimique / immunologique) |

### Subtilités de schéma à retenir pour l'ingestion
- **Espèces + voies + temps d'attente partagent le même élément** `voie-administration/voie-admin`
  (`term-va`, `term-esp`, `term-denr`, `qte-ta`, `term-unite`). Les espèces cibles se déduisent de
  ces lignes ; le temps d'attente (`qte-ta`) n'est renseigné que pour les denrées (espèces de rente).
- **Composition** : `compo/sa` (quantité + unité) et `compo/fraction` (fraction de base active).
- **GTIN** : bloc `mdv-codes-gtin/mod-vte` (lib-mod, pack-id GUID, code-gtin 8–14 chiffres) —
  distinct du bloc `modele-destine-vente` qui porte la présentation commerciale et `term-cd`.
- Identifiants UE : `perm-id` (permanent, 12 chiffres), `prod-id` (product, GUID), `pack-id` (package, GUID).

## 4. RCP — découverte majeure : texte **embarqué** dans le XML

L'élément `paragraphes-rcp/para-rcp` (`term-titre` + `contenu`) porte le **texte littéral des
rubriques du RCP directement dans le XML** — pas seulement dans le PDF. 94 362 paragraphes au total.

**Mais le remplissage clinique est partiel et dépend du statut :**

| Rubrique | Produits où elle est **non vide** |
|---|---|
| Posologie (4.9) | 2 607 / 3 212 (**81 %**) |
| Contre-indications (4.3) | 2 608 (81 %) |
| Effets indésirables (4.6) | 2 607 (81 %) |
| Interactions (4.8) | 2 607 (81 %) |
| Temps d'attente (4.11) | 2 608 (81 %) |
| Durée de conservation (6.3) | 2 608 (81 %) |

Posologie remplie **selon le statut** : statut 4 → **89 %**, mais statut 1 → **0 %**, statut 21 → 0 %,
statut 3 → 10 %. Autrement dit, **~19 % des produits** (surtout AMM récentes statut 1 et
centralisées UE, ex. METACAM) n'ont que le **squelette** de rubriques, cliniquement **vide** ; leur
texte n'existe que dans le **PDF** pointé par `lien-rcp`.

> Note : la rubrique « 4.5 Précautions particulières d'emploi » paraît à 15 % seulement, car elle est
> éclatée en sous-rubriques i)/ii)/iii) (codes 10/11/12) ; ce n'est pas un vrai manque.

## 5. Décisions de conception à valider avant de coder

**A. Statut AMM (contrainte #5).** La base ne publiant que des AMM en vigueur, je propose :
`fiche_medicament` affiche le libellé de statut fin (AMM / illimitée / renouvelée / circonstances
exceptionnelles) ; une spécialité **absente** d'une recherche est signalée « absente de la base des
AMM en vigueur » **sans jamais affirmer qu'elle est retirée** — renvoi vers l'IRCP comme source
faisant foi. On ne pourra pas répondre « X est-elle suspendue ? ». **OK ?**

**B. `rcp_rubrique` en mode hybride.** Servir la rubrique depuis le **texte structuré du XML** quand
il est non vide (81 % des cas — zéro réseau, extraction parfaitement littérale, titre de rubrique
via `term-titre`). Basculer sur le **téléchargement + cache + parsing du PDF** (rcp.py du brief)
uniquement pour les ~19 % où le `contenu` est vide. Ça réduit fortement le risque PDF tout en
couvrant les AMM récentes. **OK ?**

**C. Périmètre d'ingestion V2 seul.** Archive 7z → `-v` (produits) + `-d` (référence embarquée
fraîche). On ignore : ressource référence séparée (périmée), tout le V1, les Excel. **OK ?**

**D. Fraîcheur.** Données du 2026-06-04, soit ~86 jours au 29/08/2026 → **> 30 jours** : la contrainte
#4 (`avertissement_fraicheur` + lien IRCP sur chaque réponse) sera **active** dès le départ.

## 6. Test d'acceptation « méloxicam chez le chat » — déjà vérifié ✔

Requête simulée sur les données : **27 spécialités** au méloxicam **autorisées chez le chat**
(Metacam, Loxicom, Meloxidyl, Inflacam, Rheumocam, Meloxydyl, Metaxx, Melosus…), correctement
distinguées des versions chien/cheval/bovin de la même gamme. La mécanique substance→espèce
fonctionne sur les données réelles.

## Dépendances techniques confirmées sur le poste
`python3.12` ✅, `httpx`/`lxml`/`py7zr` installables ✅. **`uv` absent**, **`7z` absent**
(décompression faite en Python via `py7zr` — pas besoin d'outil système). À prévoir : installer `uv`
pour coller au brief, ou documenter un fallback `python -m venv`.
