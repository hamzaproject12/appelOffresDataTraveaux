# AO 1064435 — analyse indépendante et audit du copilote

**Objet** TRAVAUX DE LA PISTE RELIANT DOUAR LABHIRA ET DOUAR DHAR, COMMUNE D'AZLA, PROVINCE DE TETOUAN
**Acheteur** DIRECTEUR PROVINCIAL D'AGRICULTURE TETOUAN — **estimation** 8 500 000 DH — famille « Route et piste »

L'analyse du copilote a été **rejouée à l'identique en local** (même graine 1536578773, mêmes
27 concurrents probables / moyenne 30,56, même `attendu` 2,023 haute + 1,297 basse) : tous les
chiffres ci-dessous sortent du même code que la page déployée.
Base lue : `pv_travaux.db` (21 082 marchés/lots, jusqu'au 01/10/2026), 50 marchés « route et piste »
de cet acheteur, 1 455 offres.

## 1. Ce que dit l'historique de cet acheteur

Nombre d'offres selon la taille du marché et l'année (médiane) :

| estimation | 2024 | 2025 | 2026 |
|---|---|---|---|
| < 1,5 M | — | 56 (n=3) | 59 (n=1) |
| 1,5–3 M | 33 (n=5) | 26 (n=6) | — |
| 3–5 M | 30 (n=12) | 29 (n=11) | **10** (n=1) |
| 5–8 M | 26 (n=4) | — | — |
| ≥ 8 M | 20 (n=4) | 26 (n=1) | **14** (n=2) |

Deux effets nets : le nombre d'offres **baisse quand l'estimation monte** (classe de qualification
exigée) et il a été **divisé par deux en 2026**. Les quatre marchés 2026, tous propres
(`source=extrait_html`, aucune alerte, estimation directe) :

| date | estimation | offres | P/E | taux gagnant | fenêtre gagnante de notre offre |
|---|---|---|---|---|---|
| 04/05/2026 | 14 984 949 | 14 | 1,0018 | 1,0001 | 1,0005 – 1,0015 (0,10 pt) |
| 15/06/2026 | 925 603 | 59 | 0,9859 | 0,9812 | 0,9815 – 0,9855 (0,40 pt) |
| 22/06/2026 | **8 395 416** | **14** | **0,9920** | **0,9909** | **0,9910 – 0,9920 (0,10 pt)** |
| 11/08/2026 | 3 434 172 | 10 | 1,0017 | 1,0008 | 1,0010 – 1,0015 (0,05 pt) |

Le marché du 22/06/2026 (c991299) est le **jumeau** du nôtre : même acheteur, même nature,
estimation à 1,2 % près. Ses 14 offres : 0,8000 · 0,9811 · 0,9830 · **0,9909** · 0,9935 · 0,9949 ·
0,9967 · 0,9974 · 1,0007 · 1,0014 · 1,0026 · 1,0034 · 1,0090 · 1,0210.

**La fenêtre gagnante fait 0,00 à 1,00 point de large (médiane 0,10 pt sur les 13 marchés
≥ 6 M DH ou de 2026) et se place juste sous P.** Rien n'a jamais gagné sous 0,982 : sur les
50 marchés de cet acheteur, une offre à 0,82–0,98 gagne **0 fois sur 50**.

## 2. Ma prévision

| | valeur | base |
|---|---|---|
| nombre d'offres | **12 à 16, central 14** | 14 et 14 sur les deux marchés ≥ 8 M de 2026 ; 10 à 3,4 M |
| P/E | **0,999** (80 % : 0,986 – 1,019) | médiane des 11 marchés ≥ 6 M DH ; 2026 : 0,9859 / 0,9920 / 1,0017 / 1,0018 |
| offres extrêmes | **0 à 2, très probablement 1 basse à ~0,80** | 7,35 % hautes et 5,98 % basses sur 1 455 offres ; 1 sur 38 dans les 3 marchés 2026 |
| point | **0,9910 = 8 423 500 DH** | gagne 4/13 (31 %) sur les marchés ≥ 6 M ou 2026, 4/12 (33 %) sur ceux à ≤ 22 offres |
| second choix | 1,0010 = 8 508 500 DH | 3/13 (23 %) et 3/12 (25 %) |

Avec ~14 offres au lieu de ~28, **une seule offre au plancher déplace P de 0,7 point** (0,35 point
à 28 offres), soit 7 fois la largeur de la fenêtre gagnante : sur cet AO, l'incertitude de l'étape E
domine tout le reste. L'intervalle du prix de référence devrait donc s'élargir, pas se resserrer.
Réserve : 12 à 13 marches comparables seulement, l'écart-type d'un taux de 31 % y est de ±13 points.

## 3. Audit de l'analyse du copilote

### KO 1 — le nombre de concurrents est doublé (27 contre ~14)

Décomposition exacte du 30,56 affiché :

| terme | valeur |
|---|---|
| somme des 93 probabilités de présence affichées | **13,35** |
| + inconnues annoncées (λ) | 4,68 |
| *(total « de bas en haut » du dossier lui-même)* | ***18,03*** |
| espérance du modèle A2 | 16,73 |
| rapprochée à **86,2 %** de la médiane des 50 marchés de l'acheteur (**29,0**) | 26,88 |
| recalage C2 (× 1,125 + 0,2) | **30,56** → mode 27 |

Après décalage, les 93 candidates comptent pour 19,80 offres et les sociétés hors liste pour
**10,76**. Or **86 à 100 % des soumissionnaires réels des trois marchés 2026 étaient dans la liste
des 93** (13/14, 12/14, 10/10) : il y a eu 1 ou 2 venus d'ailleurs, pas 11.
La cause est l'ancre : la médiane 29,0 est **inconditionnelle**, calculée sur 50 marchés dont la
plupart font 2–5 M DH et datent de 2024–2025. La page affiche elle-même la réponse dans
« derniers : … 15, 60, 15, 11 ». L'intervalle 80 % annoncé [15 ; 47] rate par le bas trois des
quatre réalisations 2026.

### KO 2 — la chance affichée est 2,7 fois la chance simulée

| taux | affiché | simulé brut | réel (acheteur, ≥ 6 M, n=11) |
|---|---|---|---|
| 0,820 | 14,3 % | 2,8 % | 0 % |
| 0,900 | 18,8 % | 4,1 % | 0 % |
| 0,950 | 22,8 % | 6,2 % | 0 % |
| 0,985 | 26,5 % | 9,2 % | 18 % |
| **0,989 (point recommandé)** | **28,0 %** | **10,3 %** | 18 % |
| 0,991 | 28,6 % | 10,7 % | **36 %** |
| 1,000 | 18,6 % | 5,3 % | 0 % |

La calibration D2 ne descend jamais sous ~12,6 % sur tout 0,82–1,03 : la page promet 14 % de
chances avec une offre au plancher légal sur un marché à 28 soumissionnaires, là où le simulateur
en voit 2,8 % et l'historique 0 sur 50. Rien sur la page ne dit que le chiffre est retraité.

### KO 3 — le point recommandé et la zone

Point 0,989 : 15–18 % en réel, contre 31–36 % à 0,991 — 0,2 point d'écart divise la chance par deux
(et ne vaut que 17 000 DH de prix). Zone 0,9655–0,9945 : **2,9 points de large** contre 0,05–0,40 point
de fenêtre réelle, et ses deux tiers inférieurs (0,9655–0,982) n'ont jamais gagné chez cet acheteur.

### KO 4 — corriger le nombre seul aggrave la recommandation

Même modèle, nombre ramené à 14 (sans recalage, sans décalage, 1 inconnue) :

| | offres simulées | P/E médian | point | zone |
|---|---|---|---|---|
| tel quel | 28,2 | 1,0081 | 0,9890 (28,0 % / brut 10,7 %) | 0,9655–0,9945 |
| nombre corrigé | 13,2 | 1,0091 | **0,9575** (41,3 % / brut 19,7 %) | 0,8320–0,9825 |

0,9575 gagne **0 fois sur 50**. Le défaut de fond n'est donc pas le nombre mais la **forme** des
offres simulées : le simulateur les étale trop et pose P/E à 1,008–1,009, alors que cet acheteur
tasse 13 offres sur 14 entre 0,98 et 1,02 avec P/E ≈ 0,999. Prédire P/E = 1,0081 sur les 13 marchés
comparables donne une erreur moyenne de **1,41 point**, contre **1,00 point** en prenant simplement la
médiane de l'acheteur (0,9993) : sur cet AO, la simulation est battue par une règle d'une ligne.

### KO 5 — la fenêtre de 12 mois de l'étape E n'est pas appliquée en production

`accompagnement.calculer` fait `depuis = _borne_fenetre(limite, 365)`, et `_borne_fenetre` renvoie
`"00000000"` quand `limite is None` — ce qui est le cas d'un **vrai** AO (la limite n'existe qu'en
rejeu). Le dossier le confirme : `depuis: "00000000"`, `reference.n = 135 627`, soit **toutes** les
offres de la base (24 mois), alors que le texte de la page dit « mesurée sur ses 12 derniers mois ».
Sans effet mesurable aujourd'hui (la base commence le 03/10/2024, et l'étape E avait trouvé 12 et
24 mois équivalents) mais le réglage validé n'est pas celui qui tourne. Correctif : à défaut de
`limite`, partir de la dernière date visible de l'historique (`mem.dates[ctx.n - 1]`).

## 4. Ce qui marche bien

- **Liste des candidates** : 86 à 100 % de rappel des soumissionnaires réels des trois marchés 2026.
  Le classement tient : les 7 premières sont présentes 2 à 4 fois sur 4, les cinq suivantes 0 ou 1.
- **Étape E, niveau de référence** : 9,17 % hautes / 5,56 % basses annoncées contre **7,35 % / 5,98 %**
  mesurées sur les 1 455 offres de cet acheteur.
- **Étape E, désignation** : STE ELBOUAZZAOUI ABDELLATIF est étiquetée « offres extrêmes régulières »
  (p_bas 14,4 % sur 12 offres) — c'est exactement elle qui a posé l'offre à **0,8000** du marché
  jumeau. L'intuition de départ (« ils poussent à −19/−20 % ») se vérifie nommément.
- **Intervalle 80 % du P/E** [0,9920 ; 1,0237] : contient 3 des 4 réalisations 2026.
- **Étape ⑥** sans verdict : normal, aucun coût n'est enregistré dans le profil. Conséquence à garder
  en tête : le point recommandé est le maximum de la *chance*, pas du gain net.

## 5. Suites proposées

1. Rendre l'ancre de l'acheteur **conditionnelle** : taille du marché (classe de qualification) et
   récence, au lieu de la médiane des 3 ans. La borne basse de l'intervalle 80 % doit descendre.
2. Recaler le terme des **sociétés hors liste** (λ) sur le rappel observé de la liste (86–100 %).
3. Afficher **les deux chances** (simulée et calibrée), ou borner la calibration par la chance brute :
   une chance plancher de 13 % sur toute la grille n'est pas défendable.
4. Resserrer la **forme** des offres simulées autour de P (c'est le critère de fidélité resté KO à
   l'étape E) ; c'est lui qui déplace le point recommandé, pas le nombre.
5. Corriger `_borne_fenetre` pour les vrais AO (KO 5).
