# Ancre du nombre de concurrents : conditionnée par la taille et l'âge

Correctif du défaut n° 1 de `rapports/analyse_ao_1064435.md` : sur l'AO 1064435 le copilote annonçait
27 concurrents probables (moyenne 30,6) contre ~14 réels, parce que l'ancre de l'acheteur était la
médiane **inconditionnelle** de ses 50 marchés de la famille sur 3 ans (29,0), pesée à 86 %.

## Ce qui change

`probables.historique_acheteur` renvoie, pour chaque marché visible de l'acheteur dans la famille de
l'AO, le triplet (nombre de sociétés, écart de taille |log(estimation du marché / de l'AO)|, âge en
jours). `poids_historique` en tire un poids `exp(−écart / a) × exp(−âge / τ)`, `mediane_ponderee`
l'ancre H, et `corriger_par_historique` prend l'**effectif pondéré** comme n dans `w = n / (n + k)`.
`a = 0` et `τ = 0` redonnent exactement l'ancre A2 (vérifié : l'AO 1064435 ressort alors à 30,5579 de
moyenne et 27 probables, au chiffre près). Réglages dans `probables.json`, mesure par
`python -m copilote.mesures_probables ancre`, qui règle k, σ_h, a et τ sur les marchés **impairs** de
2025 — ceux que la régression des coefficients n'a pas vus — avec le critère de l'étape A2.
`_ajuster_suite` appelle le même `_ajuster_ancre` : un `ajuster` complet ne perd plus ces réglages.

## Réglé sur 2025 (600 marchés impairs)

| ancre | couverture | erreur moyenne | largeur |
|---|---|---|---|
| sans ancre | 0,813 | 6,06 | 15,00 |
| A2 (a = 0, τ = 0) | 0,795 | 5,845 | 12,35 |
| **retenue : τ = 365 j, a = 0** (k = 8, σ_h = 0,4) | 0,792 | **5,817** | 12,62 |
| taille et récence (a = 0,35, τ = 365) | 0,812 | 5,95 | 12,53 |

Le terme de taille a été écarté **pour 0,002 de couverture** (0,812 contre la tolérance de ±1 point)
puis sur 0,1 soumissionnaire d'erreur : les deux réglages sont à ~1 point de la cible de 80 %, en sens
opposés. Le départage est dans le bruit.

Le balayage a été relancé avec le code livré, en partant cette fois du réglage retenu au lieu du défaut
de A2 : même point d'arrivée (τ = 365, a = 0, k = 8, σ_h = 0,4 ; couverture 0,792, erreur 5,817,
largeur 12,618) sur 91 combinaisons essayées. C'est un point fixe, le réglage ne dépend pas du départ.

## Mesuré sur 2026

500 marchés, graine 1 (`mesurer`) :

| ancre | dans la fourchette | erreur moyenne | largeur |
|---|---|---|---|
| A2 | 0,846 | 5,180 | 13,29 |
| **retenue (τ = 365)** | 0,834 | **5,174** | 13,66 |
| taille et récence | 0,840 | 5,366 | 15,11 |

500 autres marchés hors échantillon, graine 11 (`cible.py`, par sous-ensemble) :

| sous-ensemble | n | A2 | τ = 365 | taille et récence |
|---|---|---|---|---|
| tous | 500 | 0,776 / 5,93 / 10,3 | 0,780 / **5,83** / 10,7 | **0,802** / 5,87 / 12,1 |
| l'ancre déplace beaucoup (> 0,6) | 100 | 0,720 / 5,43 | 0,720 / 5,21 | **0,780** / **5,20** |
| historique d'une autre taille | 224 | 0,763 / 5,03 | 0,790 / 4,89 | **0,826** / 5,00 |
| acheteur sans historique | 92 | 0,739 / 9,89 | identique | identique |

(couverture / erreur moyenne / largeur)

**Décision.** τ = 365 j, a = 0 — ce que le réglage sur 2025 a retenu, neutre à légèrement meilleur sur
les deux échantillons de 2026. Le terme de taille **n'est pas adopté** : il gagne 6 points de
couverture sur le sous-ensemble qu'il visait (historique d'une autre taille : 0,763 → 0,826) mais
élargit la fourchette de 1,8 à 2,5 points partout, et il perd sur l'erreur moyenne de l'échantillon
graine 1. Le mécanisme reste dans le code, piloté par un réglage, et c'est un point ouvert de D3.

## Effet sur l'AO 1064435

| réglage | effectif pondéré | poids | cible | probable | 80 % |
|---|---|---|---|---|---|
| A2 | 50,0 | 0,862 | 26,88 | 27 | [15 ; 47] |
| **retenue (τ = 365)** | **11,5** | 0,590 | 23,15 | **23** | [13 ; 42] |
| taille et récence (non adopté) | 2,2 | 0,215 | 18,39 | 17 | [8 ; 35] |

Réel attendu ~14. La récence seule corrige un tiers de l'écart et fait descendre la borne basse de la
fourchette de 15 à 13, donc sous le réel. Elle ne suffit pas, et la raison est mesurée : les marchés
récents de cet acheteur comprennent les trois tranches de la commune Zaitoune à 988 026 DH, qui ont
attiré 45, 56 et 61 soumissionnaires ; sans terme de taille elles tirent l'ancre vers le haut.

## Limites

- Le défaut n'est pas systématique : sur 500 marchés de 2026 le modèle **sous**-prévoit deux fois plus
  souvent qu'il ne sur-prévoit (10,2 % contre 5,2 % hors fourchette), et la tranche à 16 soumissionnaires
  et plus reste à 46 % de couverture avec 54 % de vrais nombres au-dessus de la fourchette. L'AO 1064435
  est dans la minorité sur-prévue : l'ancre n'est pas le levier du biais principal.
- Les quatre autres défauts de `analyse_ao_1064435.md` (chance affichée 2,7× la chance simulée, point
  recommandé, forme des offres simulées, fenêtre de 12 mois de l'étape E non appliquée) ne sont pas touchés.

## Tests

`python -m unittest discover -s tests -q` : **455 tests, OK**. `python tester_ao_ouverts.py` : tous les
contrôles passent. Cinq tests nouveaux dans `tests/test_copilote_a2.py` (`HistoriqueDuNombre`) : écart
mesuré en log, poids par taille et récence, médiane pondérée, ancre visant les marchés comparables,
rétrocompatibilité des nombres nus.

## À tester par Hamza

1. Ouvrir l'analyse d'un AO d'un acheteur qui a beaucoup d'historique dans la famille (une DPA, un
   conseil provincial) et lire l'étape ② : la ligne « Historique de l'acheteur » doit annoncer le nombre
   de marchés, l'**effectif pesé par la taille et l'âge** quand il diffère, et la médiane ; si la
   pondération change la médiane, l'ancienne est rappelée barrée à côté.
2. Vérifier que le nombre probable et la fourchette 80 % ont baissé par rapport à la prévision figée de
   la veille sur les AO d'acheteurs dont l'historique est ancien, et qu'ils n'ont pas bougé pour un
   acheteur dont tous les marchés de la famille sont de l'année.
3. Décocher une société dans l'étape ② : le nombre doit se recalculer dans le navigateur comme avant
   (δ et σ' viennent du dossier, ils ne sont pas recalculés côté page).
4. Un acheteur inconnu dans la famille de l'AO : la ligne doit toujours dire que le nombre vient du seul
   modèle, sans chiffre d'ancre.
