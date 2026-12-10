# Étape E — Les sociétés à offres extrêmes

**Fait de départ.** Une offre à 1,19 ne gagne jamais quand les autres sont à 1,01. Elle ne cherche pas à
gagner : elle entre dans la moyenne, donc elle déplace le prix de référence P = (moyenne des offres
admises + estimation) / 2. La fenêtre gagnante fait 0,1 à 0,3 point ; une offre extrême déplace P
d'environ 1,3 point. C'est elle qui décide de qui gagne.

Vocabulaire neutre (règle juridique du projet) : « offre extrême », « société à offres extrêmes ». Ce
sont des faits statistiques de niveau d'offre, jamais des accusations. Le copilote ne propose rien à
personne : il prévoit ce que les autres vont déposer.

## 1. Le phénomène, mesuré

`python -m copilote.mesures_accompagnement decrire` — 135 627 offres, 10 518 sociétés, 20241003 → 20261001.

| | part | niveau médian |
|---|---|---|
| offres HAUTES (taux > 1,10) | **14,45 %** | 1,1772 |
| offres BASSES (taux < 0,90) | **2,62 %** | 0,8050 |

Où elles se posent précisément :

| hautes | part des hautes | | basses | part des basses |
|---|---|---|---|---|
| 1,1000–1,1500 | 31,5 % | | sous 0,8000 (écartées) | 7,5 % |
| 1,1500–1,1800 | 21,4 % | | **0,8000–0,8051** | **44,3 %** |
| 1,1800–1,1949 | 18,8 % | | 0,8051–0,8200 | 17,7 % |
| 1,1949–1,1951 | 2,1 % | | 0,8200–0,8500 | 11,2 % |
| 1,1951–1,2000 | 24,6 % | | 0,8500–0,9000 | 19,3 % |
| au-delà de 1,20 | 1,6 % | | | |

44 % des offres basses se posent entre 0,8000 et 0,8051 : juste au-dessus du seuil légal d'exclusion de
−20 % (décret 2-22-431). C'est le maximum de déplacement de P vers le bas sans être écartée.

**57,9 % des marchés** contiennent au moins une offre haute, 9,2 % au moins une basse.

Sociétés les plus concernées (au moins 10 offres) : 3 190 sociétés. Les extrêmes : `estarbatiment`
27 offres dont 100 % hautes (niveau médian 1,1969), `hydromec` 16/100 %, `allumsadaka` 15/100 %,
`sonacertrav` 31 offres dont 67,7 % hautes et 22,6 % basses, `stdgharb` 12 offres dont 75 % basses.

## 2. Est-ce que ça se reproduit ? (la question qui décide de tout)

`… stabilite` — on apprend sur les 12 mois avant le 01/10/2025, on vérifie sur les 12 suivants.
2 572 sociétés présentes dans les deux périodes avec au moins 5 offres.

| comportement en période 1 | sociétés | part extrême période 1 | **période 2** |
|---|---|---|---|
| jamais d'offre extrême | 758 | 0,0 % | **8,2 %** |
| moins de 15 % | 787 | 8,9 % | 12,0 % |
| 15 à 35 % | 647 | 23,5 % | 21,4 % |
| 35 à 65 % | 296 | 47,5 % | 36,4 % |
| plus de 65 % | 84 | 77,9 % | **51,4 %** |

Corrélation entre les deux périodes : **0,560**. AUC de « cette société fera plus de 15 % d'offres
extrêmes » : **0,759**. L'échelle est monotone et le classement tient. C'est prévisible.

## 3. Quelle longueur d'historique ?

`… fenetre` — prévision des 12 mois à partir du 01/10/2025 :

| fenêtre apprise | sociétés documentées | erreur absolue moyenne | AUC |
|---|---|---|---|
| 6 mois | 1 869 | 0,1285 | 0,752 |
| **12 mois** | **2 572** | **0,1267** | **0,759** |
| tout l'historique (26 mois) | 2 572 | 0,1267 | 0,759 |

12 mois font aussi bien que tout l'historique et mieux que 6 mois, avec 700 sociétés de plus
documentées. **La fenêtre d'un an demandée par Hamza est la bonne**, c'est mesuré.

## 4. Ce qui a été construit

`copilote/accompagnement.py` — pour chaque société candidate, sur ses 12 derniers mois :
probabilité de déposer une offre haute, probabilité d'en déposer une basse, et le niveau de chacune.

Deux rapprochements, pour ne jamais extrapoler sur trois offres :
- **la société vers le niveau de référence de l'AO**, poids n / (n + 3) ;
- **le niveau de référence lui-même**, mesuré sur les marchés similaires des 12 derniers mois,
  rapproché de toute la fenêtre avec le poids n / (n + 300) offres.

Ce deuxième rapprochement n'était pas dans la première version et c'était une erreur mesurable : un
seuil brut (« moins de 200 offres similaires → on prend toute la base ») faisait sauter la prévision de
6–10 % à 14,4 % d'un AO à l'autre, et les sociétés non identifiées héritaient du mauvais chiffre.

`copilote/simulateur.py::tirer_extreme` et `statique/simulateur.js::tirerExtreme` — un tirage de mode
avant le tirage du taux : offre haute, offre basse, ou rien. Les sociétés non identifiées déposent au
niveau de référence. Quand une société n'a aucune offre extrême connue, **aucun nombre au hasard n'est
consommé** : les cas de test d'avant l'étape E restent valables à l'identique.

## 5. Avant / après, sur 200 marchés de 2026

`python -m copilote.mesures_simulation mesurer --n 200 [--sans-extremes]`

| critère | sans E | E, seuil brut | **E, référence lissée** |
|---|---|---|---|
| erreur sur le prix de référence (MAE) | 0,0262 | 0,0234 | **0,0234** |
| erreur médiane | 0,0186 | 0,0180 | **0,0169** |
| vrai P dans l'intervalle 80 % (cible 70–90 %) | 0,68 **KO** | 0,75 OK | **0,76 OK** |
| fidélité de la distribution, par marché | 16,57 pt | 5,95 pt | **4,65 pt** |
| fidélité de la distribution, cumulée | 3,14 pt | 6,45 pt | 7,58 pt |
| tranches de calibration à ±5 pt | 7/9 | 8/9 | 7/9 |
| écart du point recommandé à l'optimum après coup | −5,2 pt | −0,9 pt | **−0,9 pt** |
| tranches où la règle bat le taux fixe de 2025 | 3/4 | 1/4 | 1/4 |

**Ce qui gagne.** L'erreur sur le prix de référence — le chiffre qui décide de qui gagne — baisse de
0,0262 à 0,0234, et la couverture de l'intervalle 80 % repasse dans la cible. La fidélité par marché,
qui était à 16,57 points d'écart (la tranche « 1,1 et plus » était sous-produite de 16,6 points),
tombe à 4,65. Le point recommandé passe de 5,2 points à **0,9 point** de l'optimum calculé après coup.

**Ce qui recule, et pourquoi.** La fidélité *cumulée* passe de 3,14 à 7,58 points sur la tranche
« 1,1 et plus » (26,7 % simulés contre 20,3 % réels). La cause n'est pas l'étape E : le simulateur
sous-produit les soumissionnaires dans les gros marchés (9,0 simulés contre 18,1 réels dans la tranche
« 8 concurrents et plus »), et ce sont justement les marchés où les offres hautes sont rares en
proportion. Le cumul est donc dominé par les petits marchés. Le critère propre est celui par marché,
et il s'améliore d'un facteur 3,6.

Le critère « bat le taux fixe de 2025 » recule de 3/4 à 1/4. Il est dominé par les marchés à 1–2
concurrents, où offrir au plancher 0,82 gagne 95 % du temps et où aucun modèle ne fait mieux : c'est la
limite déjà signalée en D2 (§ 8, « gain moyen par marché plutôt que dirhams totaux »).

## 6. Vérification sur un AO complet : REJEU-03

Aménagement hydro-agricole, commune de Zaouite Ahensal, DPA d'Azilal, estimation 2 362 440 DH.

Ce que le copilote a prévu : 115 sociétés candidates, 10,7 soumissionnaires attendus, prix de
référence médian **1,0168** (intervalle 80 % : 0,9985 à 1,0423), **0,86 offre haute et 0,35 offre
basse attendues**, point recommandé **0,8275** pour une chance annoncée de 42,9 %.

Les quatre sociétés qui pèsent le plus sur le prix de référence, d'après l'étape E :

| société | prob. de venir | p. offre haute | p. offre basse | niveau haut | offres sur 12 mois |
|---|---|---|---|---|---|
| STE SADECOM | 0,236 | 0,398 | 0,103 | 1,1987 | 66 |
| MENADRIP | 0,201 | 0,349 | 0,235 | 1,1995 | 70 |
| WAY PROJETS | 0,336 | 0,178 | 0,137 | 1,1991 | 78 |
| STE AWRACH TADLA | 0,228 | 0,155 | 0,253 | 1,1941 | 45 |

Le vrai résultat : **5 offres seulement**, toutes sérieuses, entre 1,0055 et 1,0143. **Aucune offre
extrême.** Vrai prix de référence 1,00452, gagnant STE TAGOUNT BUILDING à 1,00549.

Rejeu exact de notre offre insérée parmi les cinq vraies :

| notre taux | P/E rejoué | notre rang | gagne |
|---|---|---|---|
| **0,8275 (recommandé)** | 0,98939 | **1** | **OUI** |
| 0,95 | 0,99960 | 1 | OUI |
| 1,0054 | 1,00421 | 1 | OUI |
| 1,0060 | 1,00426 | 3 | non |
| 1,0100 | 1,00460 | 4 | non |

**Le point recommandé aurait gagné.** Avec seulement 5 offres groupées à 1,005–1,014, une offre à
0,8275 tire la moyenne assez bas pour que P passe sous tout le groupe : notre offre devient la seule
sous P, donc la mieux-disante. Tout taux jusqu'à 1,0054 gagnait aussi.

Ce que le copilote a mal vu : 10,7 soumissionnaires prévus contre 5, 1,2 offre extrême attendue contre
0, prix de référence 1,2 point trop haut. Le vrai P reste dans l'intervalle 80 % annoncé, et la
décision de prix est juste malgré ces trois erreurs — parce qu'en faible concurrence la zone gagnante
est large.

## 7. FEU VERT

| critère | résultat |
|---|---|
| le phénomène existe et est mesuré | **OK** — 14,45 % de hautes, 57,9 % des marchés |
| le comportement se reproduit d'une année sur l'autre | **OK** — corrélation 0,560, AUC 0,759 |
| la fenêtre de 12 mois est justifiée | **OK** — mieux que 6 mois, égale à 26 mois |
| l'erreur sur le prix de référence baisse | **OK** — 0,0262 → 0,0234 |
| le vrai prix de référence est dans l'intervalle 80 % | **OK** — 0,68 → 0,76 (cible 70–90 %) |
| fidélité de la distribution à ±2 points par marché | **KO** — 16,57 → 4,65, toujours au-dessus de 2 |
| fidélité cumulée à ±2 points | **KO** — 3,14 → 7,58 (cause : nombre de soumissionnaires, § 5) |
| la règle bat le taux fixe de 2025 | **KO** — 3/4 → 1/4 (dominé par les marchés à 1–2 concurrents) |
| les deux copies du simulateur donnent le même résultat | **OK** — 451 tests passent |

## 8. Suites

1. **Le nombre de soumissionnaires dans les gros marchés** (9,0 simulés contre 18,1 réels) : c'est la
   cause de la fidélité cumulée KO et ça touche aussi l'étape A. À reprendre avant d'affiner l'étape E.
2. **La part d'offres extrêmes croît avec la concurrence** : en faible concurrence le modèle en produit
   trop, en forte pas assez. Conditionner la probabilité au nombre de soumissionnaires attendu.
3. **Le critère de comparaison au taux fixe** reste à changer comme prévu en D3 : gain moyen par
   marché, et séparément par tranche de concurrence, car les marchés à 1–2 concurrents écrasent tout.

## À tester par Hamza

1. Ouvrir la page d'analyse d'un AO, étape ④ « Les taux de chaque société » : la ligne
   **« Offres extrêmes attendues sur cet AO »** donne le nombre d'offres hautes et basses prévues et
   de combien elles déplacent le prix de référence.
2. Déplier le détail d'une société : le paragraphe **« Offres extrêmes »** donne ses offres des 12
   derniers mois, le niveau de référence des marchés similaires, et ce qui est retenu pour la
   simulation. Vérifier sur une société connue pour offrir haut que l'étiquette correspond.
3. Retirer une société à offres extrêmes de la liste : la simulation ⑤ doit se recalculer et le prix
   de référence prévu doit baisser visiblement.
4. Vérifier la lisibilité du nouveau paragraphe à 390 px.
