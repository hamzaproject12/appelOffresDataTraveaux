# Copilote — étape D2 : corriger la cause du critère KO de D

**Statut : D2 est acceptée et fusionnée dans `main` (décision de Hamza, 19/11/2026), avec deux critères FEU
VERT sur quatre KO et assumés** : la règle ne bat la règle fixe de 2025 qu'à un coût sur trois, mais les
écarts des deux autres ne sont pas significatifs (§ 6) ; la calibration passe 8 tranches sur 10, et l'une des
deux manquées ne compte que 2 points de mesure (§ 4). Ce qui reste est l'étape D3 (§ 8). Ce rapport dit ce qui
est corrigé, ce qui reste KO, et de combien.

Tests : `python -m unittest discover -s tests -t .` → **448 OK** (19 nouveaux : foule, fidélité, calibration par taille, frais fixes). `python tester_ao_ouverts.py`
→ tous les contrôles passent. `serveur.py` n'est pas modifié.

Commandes, dans l'ordre. Tout ce qui se règle est choisi sur 2025, jamais sur 2026.

```
python -m copilote.mesures_simulation foule --n 150                     bande de la foule, facteur de marché,
                                                                        échelle de la forme, aléa de la part de foule
python -m copilote.mesures_simulation mesurer --annee 2025 --n 1000 --facteur 1.0 --courbes c2025.pkl
python -m copilote.mesures_simulation calibrer --courbes c2025.pkl      calibration (nombre de tranches par
                                                                        validation croisée sur 2025)
python -m copilote.mesures_decision courbes --n-2026 500 --n-2025 1000
python -m copilote.mesures_decision regle-simple
python -m copilote.mesures_decision backtest                            lissage, seuils GO, backtest 2026
python -m copilote.mesures_simulation tout                              mesures C2 + fidélité, 2026 et REJEU
```

Sorties : `rapports/copilote_etape_D2_foule.json` (réglages de la foule),
`rapports/copilote_etape_D2_mesures.json` (backtest de la décision ; celui de D n'est pas réécrit),
`rapports/copilote_etape_C2_mesures.json` (mesures C2 + fidélité : ce fichier porte maintenant la mesure de
D2 ; les valeurs de C2 citées au § 7 sont celles de la version commitée en D). Les courbes de chance gardées
entre deux mesures (`rapports/decision_courbes_*.pkl`, 15 à 30 Mo) ne sont pas versionnées.

## 0. La cause du KO de D, mesurée

En D, la règle « GO + prix recommandé » battait « toujours 0,95 » aux trois coûts mais perdait de 1 à 16 %
contre le meilleur taux fixe de 2025. Cause mesurée sur la base (135 627 offres, 18 404 gagnants) :

| tranche de taux | offres | gagnants |
|---|---:|---:|
| 0,9950 – 0,9995 | 7,21 % | 5,70 % |
| 0,9995 – 1,0005 | 5,90 % | 5,55 % |
| 1,0005 – 1,0050 | **20,55 %** | **13,68 %** |
| 1,0050 – 1,0200 | 23,58 % | 24,35 % |
| 1,0200 – 1,0500 | 9,80 % | **12,57 %** |

Un tiers des offres sont posées **sur l'estimation** ; les gagnants y sont sous-représentés et
sur-représentés un peu plus haut. Le simulateur de C2 tirait chaque offre dans une gaussienne autour du taux
habituel de la société : il ne pouvait pas produire cette foule, d'où le creux de chance à 1,00 et un prix
recommandé collé à 1,006.

**Deuxième cause, trouvée en route et plus importante encore** : la chance annoncée était très pessimiste sur
les gros marchés, qui portent **76 % des dirhams** (les 10 % de marchés les plus gros de 2026). Sur ces
marchés, à un prix de 1,02, la chance annoncée était de 54 % pour **76 %** de victoires réelles. La règle
jouait donc trop bas là où se trouve l'argent.

## 1. Ce qui change dans le modèle

**La foule.** Une offre est d'abord « dans la foule » ou non. Dans la foule, son taux est tiré dans une forme
empirique commune (classes de 0,0005, cumulées), **sans l'effet de marché ni le décalage d(N)** : elle est
posée sur l'estimation. La probabilité d'y être est propre à chaque société (part de ses offres passées dans
la bande, pondérée comme ses taux, rapprochée de la part du segment avec le poids `k_foule`) ; les concurrents
non identifiés prennent celle du segment. Un aléa commun au marché (`foule_dispersion`, sur l'échelle du
logit) fait qu'un marché peut être presque tout en foule et un autre presque pas.

**La forme hors foule.** Les offres hors foule ne suivent plus une gaussienne mais la **forme du segment**
(ses quantiles hors foule), recentrée sur le taux de la société et ramenée à sa dispersion propre. La vraie loi
est un pic juste au-dessus de l'estimation avec une longue queue ; une gaussienne assez large pour la queue
place trop peu d'offres juste au-dessus de 1,00.

**μ et σ.** Le taux et la dispersion d'une société sont mesurés **hors foule** pour la simulation
(`hors_foule`), et l'effet de marché aussi (une offre posée sur l'estimation ne dit rien du niveau du marché).
Les valeurs **affichées** à l'étape ④ ne changent pas : ce sont toujours toutes ses offres. La page montre en
plus, pour chaque société, sa probabilité d'offrir sur l'estimation, celle du segment et celle retenue.

**La calibration** passe de trois à six termes :

```
chance = logistique(a + b · logit(chance simulée) + g · (x − 1) + h · (x − 1)² + e · T + f · (x − 1) · T)
T = log₁₀(estimation / 1 M DH)
a = −0,02127   b = 0,68552   g = −3,69528   h = −15,44946   e = 0,56413   f = 0,13464
```

`h` courbe la correction en prix ; `e` et `f` disent qu'un gros marché se gagne plus souvent que la simulation
ne l'annonce, surtout à prix élevé. Apprise sur **986 marchés de 2025** (79 866 couples). Le nombre de
tranches de nombre prévu est choisi par **validation croisée à 5 blocs sur 2025** : une seule tranche
(log-perte 0,49777 ; 2 tranches 0,49798, 3 tranches 0,49813, 5 tranches 0,50016). Les six termes battent les
trois de C2 : 0,4978 contre 0,5087.

**Compatibilité.** Un modèle figé d'avant D2 n'a ni clé `foule` ni clé `forme` : aucun tirage de plus n'est
fait et le résultat est exactement celui d'avant (trois cas communs le vérifient). Les prévisions figées ne
sont pas recalculées.

## 2. Réglages de la foule, choisis sur 2025 (150 marchés hors échantillon)

`python -m copilote.mesures_simulation foule --n 150` → `rapports/copilote_etape_D2_foule.json`.
24 jeux essayés (4 bandes × 2 facteurs de marché × 5 aléas) ; voici le meilleur aléa de chaque couple :

| bande de la foule | facteur de marché | aléa ν | pire écart de fidélité | intervalle 80 % | erreur sur P |
|---|---:|---:|---:|---:|---:|
| 0,995 – 1,005 | 1,0 | 0,0 | 16,09 pt | 0,680 | 0,0200 |
| 0,995 – 1,005 | 1,8 | 0,0 | 18,17 pt | 0,760 | 0,0200 |
| 0,99 – 1,03 | 1,8 | 1,5 | 2,13 pt | 0,680 | 0,0206 |
| **0,98 – 1,04** | **1,0** | **1,0** | **1,75 pt** | 0,600 | 0,0204 |
| 0,98 – 1,04 | 1,8 | 1,5 | 2,25 pt | 0,667 | 0,0207 |
| 0,97 – 1,05 | 1,8 | 1,0 | 1,74 pt | 0,640 | 0,0206 |

Retenu : **bande 0,98 – 1,04** (120 classes de 0,0005), facteur de marché **1,0** (il était de 1,8 en C2),
échelle de la forme **1,0**, aléa de la part de foule **1,0**. Une exploration préalable plus large (facteurs
0,4 à 1,8, échelle 0 et 1, aléas 0 à 2,5) a montré que l'échelle ne change presque rien (0,1 point) et que
seule la largeur de la bande fait tomber l'écart de fidélité : 14 à 18 points avec la bande étroite, 4,8 avec
0,995–1,02, 2,3 avec 0,98–1,04. La raison est simple : le pic réel est large de 1,5 point de pourcentage,
alors que les taux des sociétés diffèrent de ±3 points ; décaler la forme société par société étale le pic et
le détruit. Seule une bande **ancrée sur l'estimation** le garde.

## 3. Fidélité de la distribution (2026, 500 marchés, 493 attribués)

| tranche de taux | offres simulées | offres réelles | écart |
|---|---:|---:|---:|
| moins de 0,90 | 2,23 % | 3,12 % | −0,89 pt |
| 0,90 – 0,95 | 1,70 % | 1,40 % | +0,30 pt |
| 0,95 – 0,98 | 1,48 % | 2,03 % | −0,55 pt |
| 0,98 – 0,995 | 6,46 % | 5,13 % | +1,33 pt |
| 0,995 – 0,9995 | 6,81 % | 7,61 % | −0,80 pt |
| 0,9995 – 1,0005 | 5,47 % | 5,85 % | −0,39 pt |
| 1,0005 – 1,005 | 18,02 % | 19,93 % | −1,91 pt |
| 1,005 – 1,02 | 22,90 % | 22,54 % | +0,37 pt |
| 1,02 – 1,05 | 11,36 % | 9,31 % | **+2,05 pt** |
| 1,05 – 1,10 | 7,06 % | 5,79 % | +1,27 pt |
| 1,10 et plus | 16,51 % | 17,29 % | −0,78 pt |

**Pire écart : 2,05 points**, pour un seuil de 2,00 : KO de 0,05 point, sur une tranche. Dix tranches sur
onze sont sous 2 points. Avant D2, le pire écart était de 14 à 18 points.

La seconde lecture (chaque marché comptant pour un, `ecart_points_par_marche`) donne 12,2 points et **n'est
pas utilisable** : un marché qui n'a reçu qu'une seule offre réelle met 100 % de sa distribution dans une
tranche. Je l'ai gardée dans le JSON comme diagnostic, pas comme critère.

## 4. Calibration de la chance (2026, hors échantillon)

| chance annoncée | n | annoncée | réelle | écart |
|---|---:|---:|---:|---:|
| 0–10 % | 311 | 5,6 % | 5,5 % | +0,1 pt |
| 10–20 % | 390 | 15,1 % | 19,0 % | −3,9 pt |
| 20–30 % | 355 | 25,0 % | 25,4 % | −0,4 pt |
| 30–40 % | 437 | 35,0 % | 33,0 % | +2,0 pt |
| 40–50 % | 627 | 45,3 % | 45,8 % | −0,5 pt |
| 50–60 % | 617 | 54,9 % | 53,5 % | +1,5 pt |
| 60–70 % | 409 | 64,4 % | 62,4 % | +2,1 pt |
| 70–80 % | 225 | 74,1 % | 80,9 % | **−6,8 pt** |
| 80–90 % | 78 | 83,2 % | 80,8 % | +2,4 pt |
| 90–100 % | 2 | 94,9 % | 100 % | **−5,1 pt** |

**8 tranches sur 10 à ±5 points**, pour un seuil de 9 sur 10 : KO. En C2 c'était 7 sur 9. Les deux tranches
hors seuil sont celle de 70–80 % (225 points, −6,8) et celle de 90–100 % (**2 points seulement**).

Au point recommandé : **56,1 % annoncés contre 57,4 % réels** (−1,3 point) sur 493 marchés.

Sur les 50 plus gros marchés de 2026, l'écart à 1,02 passe de **−22 points avant D2 à −5 points**, et reste
entre −2,6 et +3,6 points partout entre 1,00 et 1,06. C'est la correction qui comptait.

## 5. Frais fixes de soumission

Profil de l'entreprise (`/copilote/entreprise`, trois champs nouveaux) :

- **préparation du dossier** (DH) ;
- **coût de la caution provisoire** (% par mois) × **durée d'immobilisation** (mois).

Frais fixes = préparation + caution × taux × durée. La caution est celle annoncée par l'AO ; sans annonce,
1,5 % de l'estimation (la page le dit). Le gain espéré devient **net** : `chance × (prix − coût) − frais`,
partout (courbe, prix recommandé, zone, tableau de choix, verdict, règle simple). Les frais étant une
constante retirée de toute la plage, ils **ne déplacent pas le prix recommandé** : ils déclassent les AO dont
le gain espéré ne les couvre pas. Un GO exige maintenant un gain espéré net au-dessus de deux seuils, en part
de l'estimation **et** en dirhams, tous deux choisis sur 2025.

Effet des frais sur le nombre d'AO en GO (sur 493 marchés de 2026) :

| frais fixes | coût 0,80 | coût 0,85 | coût 0,90 |
|---|---|---|---|
| 0 DH | 491 GO / 1 NO-GO | 490 / 1 | 492 / 1 |
| 10 000 DH | **460 GO** / 30 NO-GO | **444** / 45 | **424** / 67 |
| 30 000 DH | **397 GO** / 92 NO-GO | **360** / 130 | **323** / 167 |

Le nombre de GO baisse bien quand les frais montent, et il baisse d'autant plus que le coût est élevé.
C'est le premier levier qui fait vraiment trier la décision : sans frais, 99 % des AO étaient GO.

**Seuils et lissage choisis sur 2025** (986 marchés) : largeur de lissage du gain **±0,03** (60 points de
grille ; essais 5, 10, 20, 40, 60, 80 → 60 gagne), seuil de gain **0,5 % de l'estimation**, seuil de gain en
dirhams **0 DH**, seuil de chance **10 %**. Les seuils retenus sont les plus bas de la grille : sur 2025, les
exiger plus haut ne rapporte rien de plus, les frais fixes faisant déjà le tri.

## 6. Backtest 2026 (493 marchés attribués, marge 5 %, frais 10 000 DH par dossier)

Gain total net en M DH / AO joués / taux de victoire.

| coût | règle GO + prix recommandé | toujours 0,95 | règle simple de 2025 | meilleur taux fixe de 2025 |
|---|---|---|---|---|
| 0,80 | **678,6** / 460 / 42,6 % | 522,4 | 638,3 (1,05 / 1,03 / 1,025) | 712,3 (1,04) |
| 0,85 | **465,5** / 444 / 41,9 % | 346,6 | 509,4 (1,05 / 1,03 / 1,0275) | 498,7 (1,05) |
| 0,90 | **320,1** / 424 / 41,5 % | 170,8 | 379,3 (1,05 / 1,03 / 1,0275) | 372,8 (1,05) |

Écart à la règle simple, avec son intervalle par bootstrap sur les marchés (4 000 tirages) :

| coût | écart | intervalle 5 – 95 % | P(règle ≥ simple) | gain moyen par marché (part de l'estimation) |
|---|---:|---|---:|---|
| 0,80 | **+40,0 M** | +1 à +89 M | **0,95** | règle 0,0694 contre simple 0,0612 |
| 0,85 | −44,3 M | **−188 à +47 M** | 0,34 | règle 0,0482 contre simple 0,0460 |
| 0,90 | −59,9 M | **−193 à +48 M** | 0,22 | règle 0,0299 contre simple 0,0303 |

Autrement dit : à 0,80 la règle gagne nettement ; à 0,85 et 0,90 l'écart en dirhams **n'est pas
significatif** — l'intervalle contient zéro largement, et un seul marché (−69 M à 0,85 ; −52 et −45 M à 0,90)
le fait basculer. Les 10 % de marchés les plus gros portent 76 % des dirhams : la comparaison en dirhams
totaux est, à 493 marchés, une loterie sur une cinquantaine de dossiers. En **gain moyen par marché** (ce que
la règle maximise, marché par marché), la règle est devant à 0,80 et 0,85, à égalité à 0,90.

## 7. FEU VERT

| critère | résultat | seuil | |
|---|---|---|---|
| Mieux que « toujours 0,95 » aux 3 coûts | **3 sur 3** (+30 %, +34 %, +87 %) | 3 sur 3 | **OK** |
| Au moins aussi bien que la « règle simple de 2025 » | **1 sur 3** (+6,3 % ; −8,6 % ; −15,6 %) | 2 sur 3 | **KO** |
| Distribution des offres simulées fidèle | **2,05 points** au pire, 10 tranches sur 11 sous 2 | ±2 points | **KO (de 0,05 point)** |
| Calibration | **8 tranches sur 10** à ±5 points | 9 sur 10 | **KO** |
| Tests, `tester_ao_ouverts.py` | verts | verts | OK |

Ce que D2 a réellement corrigé, chiffres en main : fidélité de la distribution 14–18 points → **2,05** ;
biais de la chance sur les gros marchés à 1,02 **−22 → −5 points** ; calibration 7 tranches sur 9 → **8 sur
10** ; gain contre « toujours 0,95 » +17/+41/+81 % → **+30/+34/+87 %** ; écart à la meilleure règle fixe
−13/−1/−16 % → **+6/−9/−16 %**, et non significatif à deux coûts sur trois.

### Ce qui a reculé (critères de C2, à connaître avant de décider)

| critère de C2 | C2 | D2 |
|---|---:|---:|
| (a) vrai prix de référence dans l'intervalle 80 % | 0,784 | **0,656** |
| largeur de cet intervalle | 0,0776 | 0,0559 |
| (b) erreur moyenne sur le prix de référence | 0,0256 (étape 4 : 0,0263) | **0,0268** (étape 4 : 0,0263) |
| (d) tranches où le point de meilleure chance bat le taux fixe | 4 sur 4 | **2 sur 4** |
| REJEU : écart au point recommandé | +14,3 pt (déjà KO) | +23,5 pt (27 lots) |

La cause est la même pour (a) et (b) : les offres de foule étant posées sur l'estimation, le prix de référence
simulé varie moins d'un scénario à l'autre ; l'intervalle se resserre (0,078 → 0,056) et le vrai prix en sort
plus souvent, alors que la distribution des offres, elle, est devenue fidèle. L'aléa commun sur la part de
foule (ν = 1,0) regagne déjà quelques points ; ν = 2,5 rendrait les 70 % mais ferait repasser la fidélité
au-dessus de 3 points.

## 8. Ce que je propose

1. **Accepter D2 tel quel** (la foule, la calibration à six termes, les frais fixes) : la décision et le prix
   s'appuient sur la chance, et la chance est nettement mieux calibrée, surtout là où sont les dirhams. Les
   critères 2 et 4 sont KO de peu, et le critère 2 n'est pas mesurable à 493 marchés (voir § 6).
2. **D3, pour le critère 2** : juger la règle sur le **gain moyen par marché** et non sur les dirhams totaux,
   ou pondérer le backtest pour que quelques gros marchés ne décident pas de tout. C'est un changement de
   critère : il te revient.
3. **D3, pour (a) et (b)** : rendre à l'intervalle du prix de référence sa largeur en ajoutant l'incertitude
   sur le niveau — l'estimation publiée est elle-même approximative, donc un petit décalage commun pourrait
   s'appliquer aussi aux offres de foule. À régler sur 2025, en vérifiant que la fidélité reste sous 2 points.
4. **La tranche 1,02–1,05** (+2,05 points) vient de la forme hors foule, encore un peu trop à droite. Une
   bande 0,97–1,05 donnait 1,74 point sur 2025 : à réessayer avec ν = 1,0 sur 1 000 marchés.

## 9. Limites

- Le backtest ne voit que gain, chance, marge, frais et nature du marché. Éligibilité, acheteur, groupes,
  délai et plan de charge n'y sont pas.
- Les frais fixes du backtest sont forfaitaires (10 000 DH) : la caution réelle d'un marché de 2026 n'est pas
  dans la base d'historique, seule l'annonce la porte.
- La forme de la foule et celle des offres hors foule sont celles du **segment** de l'AO, pas de la société :
  à l'intérieur de la bande, une société qui se pose toujours à 0,99 n'est pas distinguée de celle qui se pose
  à 1,03.
- Les 27 lots REJEU restent trop peu nombreux pour juger la calibration (écart +23,5 points, déjà +14,3 en
  C2) ; ils sont par construction plus gros et plus disputés que la moyenne.
- Les prévisions figées d'avant D2 gardent leur ancien modèle (c'est voulu) : le suivi mélange deux
  générations de modèle.
- La bande de la foule, le facteur de marché et l'aléa ont été réglés sur 150 marchés de 2025 (pas 1 000) :
  c'est la partie du réglage la moins solide, et le pire écart de fidélité mesuré y était de 1,75 point contre
  2,05 sur 2026.

## À tester par Hamza

1. Ouvrir `/copilote/entreprise` : saisir **préparation du dossier 10 000 DH**, **coût de la caution 1 % par
   mois**, **durée 6 mois**, enregistrer. Vérifier « modifié par … le … » sous les trois champs et les lignes
   correspondantes dans l'historique en bas de page.
2. Ouvrir `/copilote/analyse/REJEU-11`, étape ⑥ : sous le prix recommandé, lire la phrase des frais fixes
   (total, dossier, immobilisation, caution annoncée ou supposée à 1,5 %). Vérifier que le **gain espéré** du
   tableau de choix a baissé d'autant et que le **prix recommandé n'a pas bougé**.
3. Toujours en ⑥ : mettre un coût proche de l'estimation (par exemple 98 %) et voir le verdict passer en
   À ÉTUDIER puis NO-GO quand les frais ne sont plus couverts ; la raison le dit en dirhams.
4. Vider les trois champs de frais : la page dit « aucun frais fixe n'est saisi : le gain espéré est brut » et
   le verdict revient à celui d'avant.
5. Étape ④, déplier une société : lire la ligne nouvelle « **Offre posée sur l'estimation** » — part de ses
   offres passées dans la bande 0,980–1,040, part du segment, part retenue, et le taux de ses autres offres.
   Vérifier que le **taux probable affiché** et sa fourchette 10–90 % sont ceux d'avant D2.
6. Étape ⑤ : la courbe de chance n'a plus de creux à 1,00. Sur un **gros** AO (estimation élevée), la chance
   annoncée est maintenant plus haute qu'avant à 1,02–1,05 : c'est la correction de taille.
7. Changer un taux de société en ④, puis décocher une société : la courbe, le prix recommandé et le verdict
   suivent ; la valeur d'origine reste barrée et « Rétablir » fonctionne.
8. Ouvrir `/copilote/suivi` : les AO figés avant D2 s'affichent comme avant (leur prévision n'est pas
   recalculée).
9. À 390 px : la section des frais fixes du profil, la ligne « offre posée sur l'estimation » en ④ et la
   phrase des frais en ⑥ ne débordent pas.
