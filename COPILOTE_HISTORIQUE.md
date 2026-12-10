# Copilote de soumission — dossier complet (état au 19/11/2026)

Ce document résume tout le travail mené avec Claude (conversation « Strategie AO ») : l'objectif, les règles du jeu, les décisions prises, les étapes réalisées avec leurs chiffres, l'état actuel, et ce qu'il reste à faire, avec les prompts prêts à lancer dans Claude Code.

À lire en premier dans toute nouvelle session Claude Code, avec `CLAUDE.md`.

---

## 1. L'objectif

Gagner plus d'appels d'offres (AO) de travaux publics au Maroc.

Pour chaque AO intéressant détecté par le robot, le copilote doit :
1. trouver les marchés passés similaires ;
2. prévoir quelles sociétés vont soumissionner, et les regrouper quand elles travaillent ensemble ;
3. prévoir le taux (offre ÷ estimation) de chacune ;
4. simuler l'ouverture des plis pour calculer la chance de gagner selon notre prix ;
5. recommander un prix et une décision GO / À ÉTUDIER / NO-GO, selon notre coût, notre marge et nos frais.

Chaque étape est visible et modifiable dans l'interface, pour que Hamza puisse vérifier et corriger.

---

## 2. Les règles du jeu (marchés de travaux, décret 2-22-431)

- **Prix de référence** P = (moyenne des offres admises + estimation de l'acheteur) / 2.
- **Gagnant** : l'offre la plus proche de P **par défaut** (en dessous) ; s'il n'y en a aucune, la plus proche par excès.
- **Offre anormalement basse** : une offre à plus de 20 % sous l'estimation est écartée d'office. Le copilote ne recommande jamais sous 0,82 × l'estimation, et avertit sous 0,85.
- Les sociétés évincées au dossier administratif ou technique ne comptent pas dans la moyenne.
- La logique de calcul vit dans `construire_base.py` (`prix_de_reference`, `classement_commission`). Rejouée sur 21 082 marchés et lots : prix de référence identique à 100 %, bon gagnant retrouvé dans environ 92 % des cas.
- **Classes de qualification** : pour l'Équipement et l'Agriculture, S est la plus haute, puis 1, 2, 3, 4, 5 (un chiffre plus petit = des marchés plus gros). Une classe insuffisante rend l'offre irrecevable seule ; seul un groupement déclaré peut la couvrir. Pour l'Habitat, l'ordre est inversé (6 la plus haute) : le copilote met ces cas en « à étudier ».

**Règle juridique non négociable** : le système ne propose jamais de coordonner des prix avec d'autres soumissionnaires (pas d'offres de couverture, pas de répartition de marchés). Un partenaire n'entre dans le calcul que comme groupement déclaré (une seule offre commune), sous-traitant ou fournisseur. Les groupes détectés sont des faits statistiques, présentés avec un vocabulaire neutre (« groupe de présence commune », « signal »).

---

## 3. Les données et le site

### Sources
- **Portail marchespublics.gov.ma**, lu en HTML (pas d'OCR) : fiches de consultation (amont) et extraits de PV (aval).
- **pv_travaux.db** (SQLite, reconstruite à chaque mise à jour, toujours ouverte en lecture seule par le copilote) : 18 085 marchés de travaux avec PV, 21 082 unités (marchés + lots), environ 164 000 offres, 11 631 sociétés (environ 6 100 actives, c'est-à-dire avec au moins 5 marchés). Période utile : octobre 2024 → 01/10/2026.
- **ao_ouverts.db** : les AO détectés par le robot (service séparé), envoyés par API et affichés sur la page « En cours ».
- **copilote_calcul.db** : résultats recalculables (groupes, index de similarité…).
- **copilote_retours.db** : saisies humaines, jamais effacées (avis sur les groupes, profil de l'entreprise, soumissions, prévisions figées).

### Technique
- Python, FastAPI (`serveur.py` + routeur du paquet `copilote/`), pages HTML en JavaScript natif, sans framework ni CDN.
- Les calculs interactifs (taux, simulation, décision) sont faits dans le navigateur ; une copie Python identique sert au backtest (cas de test communs).
- Hébergement Railway, projet « courteous-appreciation », service **appelOffresDataTraveaux**, volume `/data` (4 Go), limite mémoire 8 Go. Le robot de détection tourne dans un autre service (probablement **mp-bots**).
- Dépôt local : `C:\pv\pv_travaux\site`. Branche de travail `copilote`, fusionnée dans `main` à chaque étape validée. Railway déploie `main`.

### Pages
| Page | Rôle |
|---|---|
| `/ao-ouverts` (« En cours ») | AO détectés par le robot, bouton « Analyser » |
| `/copilote/analyse/{ref}` | l'analyse complète d'un AO, en 6 parties |
| `/copilote/groupes` | groupes de présence commune, fiche « autour d'une société », avis Oui / Non |
| `/copilote/entreprise` | profil de l'entreprise : qualifications, classes, coût, marge, frais fixes, partenaires |
| `/copilote/suivi` | AO soumissionnés ou figés, prévu comparé au réel |

**Accès** : tout le copilote est ouvert aux visiteurs connectés (choix de Hamza pour l'instant). L'interrupteur `COPILOTE_PRIVE=1` existe : il exige un code (`COPILOTE_ACCES`) pour le profil, la décision, les soumissions et le suivi. **À activer avant d'ouvrir le site à des clients** : aujourd'hui, tout visiteur peut voir et modifier le coût, la marge et les soumissions.

---

## 4. L'analyse d'un AO, partie par partie

| Partie | Ce qu'elle produit | Comment |
|---|---|---|
| ① L'AO | famille de travaux, nature, région, acheteur reconnu, date de coupure | mots-clés dans l'objet (`nature_mots.json`), région déduite de l'acheteur |
| ② Marchés similaires | les 50 plus proches, score sur 100 | filtre (qualification, montant entre 0,3× et 3×), puis score : objet et nature 40, acheteur 30, qualification 10, montant 10, région 5, récence 5 (TF-IDF sur caractères pour le texte) |
| ③ Sociétés probables | probabilité de venir et d'être évincée, groupes, fourchette du nombre de concurrents | régression logistique (présence sur les marchés similaires, chez l'acheteur, habituée ou non…), calibrée par segment ; nombre de concurrents = modèle combiné avec l'historique de l'acheteur, puis recalé ; groupes « en étoile » |
| ④ Taux | taux probable et fourchette 10–90 % par société | moyenne pondérée (similarité^0,5 × demi-vie de 45 jours × 4 si même acheteur), rapprochée du segment si peu d'historique ; deux profils pour les membres de groupe ; probabilité d'offrir « dans la foule » autour de l'estimation (D2) |
| ⑤ Simulation | courbe « chance de gagner selon mon prix », distribution du prix de référence, scénario central | 4 000 scénarios : qui vient, qui est évincé, effet de marché, taux, sociétés non identifiées, notre offre, règle exacte ; chance calibrée sur 2025 |
| ⑥ Décision | prix recommandé, tableau de choix, GO / À ÉTUDIER / NO-GO avec ses raisons | gain espéré net = chance × (prix − coût) − frais fixes ; maximum entre max(0,82 ; coût × (1 + marge)) et 1,20 ; éligibilité ; signaux de prudence |

Exemple réel détaillé (AO 1042468, Jerada, plantation de cactus, 1,92 MDH) : marché le plus proche à 92,3/100 (même acheteur, 61 offres) ; nombre de concurrents 18,4 attendus (modèle 17,7 combiné à la médiane de l'acheteur, 19), fourchette 7 à 31 ; TIB TRAV à 53 % (l'indice le plus fort : présent sur 8 des 11 marchés de même famille de l'acheteur) ; groupe de TIB TRAV gagnant 19 % des 98 marchés où au moins deux membres étaient présents.

---

## 5. Les groupes : comment la méthode a évolué

1. **v1 (présence mutuelle)** — idée de Hamza : une paire est suspecte si chacune est présente sur au moins 50 % des marchés de l'autre (au moins 5 marchés communs), puis groupes = cliques d'au moins 3 sociétés. Résultat : 66 groupes, 45 familles, 6 fois plus fréquents que le hasard. **Trop strict** : seulement 185 sociétés.
2. **v2 (comparaison au hasard)** : pour chaque paire, la présence commune observée est comparée à celle attendue chez les mêmes acheteurs (excès, valeur p de Poisson). Niveaux fort / moyen / faible, les paires de 2 sociétés comptent, la recherche porte sur toutes les sociétés. Résultat : **2 982 sociétés actives** ont un partenaire de niveau moyen ou fort. Avis Oui / Non / Je ne sais pas, et « Ajouter une société liée ». La page est publique, avec un bandeau juridique et la balise noindex.
3. **Fiche « autour d'une société »** (calcul dans le navigateur), sur la question de Hamza : « quand cette société gagne, qui est présent ? ».
   - **A** = victoires de X avec Y présente ÷ victoires de X ; **B** = présence de Y sur les marchés de X ; **C** = présence de X sur les marchés de Y ; **A ÷ B** : plus de 1, Y est surtout là quand X gagne.
   - **Noyau** (tour de rôle) : Y présente sur au moins 3 victoires de X, A ÷ B ≥ 1,3, et X présente sur au moins la moitié des victoires de Y.
   - **Accompagnatrice** : au moins 3 victoires de X, et A ÷ B ≥ 1,3 ou C ≥ 60 %.
   - **Concurrent direct** : gagne au moins 3 fois quand X est présente, avec A ÷ B < 1.
   - 9 sociétés au plus par groupe.
   - Exemple : STE AWRACH TADLA (107 unités, 13 victoires) : TATHNOUT HASSAN présente sur 8 de ses 13 victoires (A = 62 %, B = 41 %, C = 73 %), avec STE SONATRADIC en noyau ; TIB TRAV est son concurrent direct.
4. **Dans l'analyse d'un AO** : groupes « en étoile » (un chef de file et ses accompagnatrices directes, sans chaîner A→B→C), formés seulement entre sociétés déjà dans la liste des probables (décision de Hamza : les sociétés « probables par association » sont désactivées, code conservé). Les groupes dont le chef vient avec moins de 15 % sont repliés.

---

## 6. Historique des étapes et résultats

| Étape | Contenu | Résultat clé |
|---|---|---|
| 1 Socle | paquet `copilote/`, bases séparées, accès, données en taux, rejeu de l'attribution, bases simples | prix de référence identique à 100 % ; une offre à 0,95 gagnerait 89 % des marchés à 1–2 offres, 4 % des marchés à 8 offres et plus |
| 2–3 Groupes + page | v1, puis page de recherche et d'avis | 66 groupes ; page publique |
| 3 bis AO rejoués | 20 marchés de 2026 (27 lots) présentés comme des AO, vérité cachée, coupure la veille de l'ouverture | jeu de test « REJEU » |
| 4 Similarité | familles de travaux (95 % des objets reconnus), score sur 100, rapprochement des noms d'acheteurs | gain modeste sur la prévision du prix de référence (−0,37 point) |
| Groupes v2, fiche société, autour d'une société | voir § 5 | 2 982 sociétés couvertes |
| A Sociétés probables | probabilités, nombre de concurrents, groupes, page d'analyse v1 | top 15 : 33 % des vrais soumissionnaires ; vrai gagnant dans le top 30 : 43 % ; fourchette juste à 80 % |
| A2 | habituées, nombre recalé sur l'historique de l'acheteur, groupes en étoile, prévisions figées, réessais de la mise à jour | SAGHALI 28 % → 66 %, BOUKABOUS 30 % → 71 % |
| C / C2 Taux + simulateur | deux copies JS / Python, 80 ms dans le navigateur, nombre recalé, calibration, plancher légal | prix de référence dans l'intervalle 80 % : 78 % ; erreur 2,56 contre 2,63 pour l'étape 4 ; la zone bat le taux fixe choisi sur 2025 dans les 4 tranches |
| D Décision | profil entreprise, étape ⑥, éligibilité, scénarios, « J'ai soumissionné », suivi, interrupteur `COPILOTE_PRIVE` | gain : +17 / +41 / +81 % contre « toujours 0,95 » (coûts 0,80 / 0,85 / 0,90) ; perd encore contre la règle fixe à 1,04–1,05 — écart accepté |
| **D2** (branche `copilote`, **non fusionnée**) | la « foule » autour de l'estimation, forme des offres hors foule, calibration à 6 termes (prix, prix², taille du marché), frais fixes, gain net lissé | voir § 8 |

Les rapports détaillés sont dans `C:\pv\pv_travaux\site\rapports\copilote_etape_*.md`.

---

## 7. Les constats clés (ce que les données ont appris)

1. **Les offres se concentrent sur l'estimation** : un tiers des offres entre 0,995 et 1,005 (6 % pile à 1,000). Offrir dans cette foule gagne moins souvent ; les gagnants sont sur-représentés entre 1,02 et 1,05.
2. **Le nombre de concurrents est la variable qui pèse le plus** sur la chance de gagner (89 % à 1–2 offres, 4 % à 8 et plus).
3. **Sur un petit marché, une offre basse fait baisser elle-même le prix de référence.** Exemple avec un seul concurrent à 1,00 : offrir 0,82 donne une moyenne de 0,91 et un prix de référence de 0,955 ; le concurrent passe au-dessus, et l'offre basse gagne. D'où l'importance du coût et de la marge dans la décision.
4. **On ne peut pas nommer tous les soumissionnaires** à partir des PV : en moyenne, un vrai soumissionnaire est classé 51e sur environ 1 900 candidats. Le copilote nomme ceux qu'il peut reconnaître et simule les autres comme des concurrents non identifiés.
5. **Même une société habituée d'un acheteur ne revient qu'environ une fois sur deux.**
6. **Les 10 % de marchés les plus gros portent 76 % des dirhams** : un backtest en dirhams totaux dépend de quelques dossiers.
7. **Les groupes sont réels** : bien plus fréquents que le hasard, stables d'une année sur l'autre, avec des rôles (chef de file, accompagnatrices placées juste sous ou au-dessus du prix de référence).

---

## 8. État actuel (19/11/2026)

- **En production (`main`, commit 95a40d5b8)** : étapes 1 à D.
- **D2 est terminée mais pas fusionnée** (branche `copilote`) :
  - **Corrigé** : distribution des offres simulées fidèle (pire écart 14–18 points → 2,05) ; biais de la chance sur les gros marchés à 1,02 de −22 → −5 points ; frais fixes qui font enfin trier la décision (avec 10 000 DH de frais : environ 430 à 460 GO sur 493 au lieu de 99 % de GO) ; gain contre « toujours 0,95 » : +30 / +34 / +87 %.
  - **KO** : la règle ne bat la « règle simple de 2025 » qu'à 1 coût sur 3 (mais l'écart n'est pas significatif aux deux autres : l'intervalle bootstrap contient zéro) ; calibration à 8 tranches sur 10 (la tranche manquante 90–100 % ne contient que 2 points) ; fidélité à 2,05 points pour un seuil de 2.
  - **Recul** : vrai prix de référence dans l'intervalle 80 % : 78 % → 66 % (l'intervalle est devenu trop étroit) ; écart sur les REJEU +14 → +23 points (27 lots seulement).
- **Prévisions figées** le 03/11 pour 4 AO réels : 1044485, 1041802 lots 1 et 2, 1042468. La comparaison prévu / réel s'affichera quand leurs PV seront dans la base.
- **Portail** : injoignable depuis début novembre, puis « 503 Service Unavailable » depuis le 08/11 (maintenance, pas un blocage de Railway). La mise à jour automatique (`MAJ_HEURE=11:00`, 6 essais par jour jusqu'à 16:00 UTC) repartira seule. La base s'arrête au 01/10/2026.
- **Test REJEU-R prêt** : `python -m copilote.rejeu_recent` testera tout sur 30 marchés publiés après le 01/10, jamais vus par le modèle. C'est le vrai jugement de la méthode.
- **Profil de l'entreprise** : pas encore saisi avec les vrais chiffres de Hamza.

---

## 9. Décision en attente sur D2 — recommandation

**Recommandation : fusionner D2, puis lancer D3.**

Raisons : la décision et le prix s'appuient sur la chance de gagner, et D2 corrige le défaut le plus coûteux (la chance sous-estimée de 22 points sur les gros marchés, qui portent les trois quarts des dirhams). Les frais fixes rendent enfin la décision GO / NO-GO utile. Les deux KO principaux sont de très peu ou non significatifs. Le recul de l'intervalle du prix de référence est réel, mais il touche l'affichage de la fourchette, pas le classement des prix ; D3 le corrige.

Message à envoyer à Claude Code (session D2, ou nouvelle session) :

```
J'accepte D2 tel quel : fusionne la branche copilote dans main et pousse, puis donne-moi le numéro de commit. Mets CLAUDE.md à jour (D2 cochée, avec ses KO acceptés) et ajoute une ligne « [ ] D3 ».
```

---

## 10. Ce qu'il reste à faire, dans l'ordre

### 10.1 Fusionner D2 · Claude Code (le message ci-dessus)

### 10.2 Saisir le vrai profil de l'entreprise · Hamza
Sur `/copilote/entreprise` : qualifications et classes exactes, marge minimale, **coût habituel en % de l'estimation** (par famille de travaux si possible), frais fixes (préparation du dossier, coût et durée de la caution), partenaires déclarés. Puis tester la décision sur 3 AO ouverts connus, partie par partie (voir § 11).

### 10.3 Étape D3 · Claude Code, Opus 5.5

```
Lis CLAUDE.md et rapports/copilote_etape_D2.md (surtout § 7 et § 8). Étape D3 : corriger ce que D2 a laissé KO ou fait reculer, sans perdre ses gains. Tout se règle sur 2025 et se mesure sur 2026. Fais d'abord un plan court, attends mon accord, puis implémente.

1. Largeur de l'intervalle du prix de référence (recul de 78 % à 66 %) : ajoute une incertitude commune sur le niveau, qui s'applique aussi aux offres « de foule » (l'estimation elle-même est approximative). Règle-la sur 2025 pour que le vrai prix de référence tombe dans l'intervalle 80 % entre 70 et 90 % du temps, sans que la fidélité de la distribution dépasse 2 points par tranche.
2. Tranche 1,02–1,05 (+2,05 points) : réessaie la bande de foule 0,97–1,05 avec un aléa de 1,0, sur 1 000 marchés de 2025, et garde le meilleur réglage.
3. Critère de comparaison avec la règle simple : en plus des dirhams totaux, juge sur le gain moyen par marché (en part de l'estimation) et sur un backtest stratifié par taille de marché, avec intervalles bootstrap. Affiche les trois dans le rapport. Le critère principal devient le gain moyen par marché.
4. Calibration : ne compte que les tranches d'au moins 30 points. Si la tranche 70–80 % reste hors de ±5 points, essaie une correction propre aux chances élevées, choisie par validation croisée sur 2025.
5. Mesure aussi sur les 20 REJEU et branche tout dans python -m copilote.rejeu_recent.

FEU VERT :
- vrai prix de référence dans l'intervalle 80 % entre 70 et 90 % ;
- erreur sur le prix de référence au plus égale à celle de l'étape 4 sur les mêmes marchés ;
- distribution des offres simulées à ±2 points dans chaque tranche ;
- calibration : toutes les tranches d'au moins 30 points à ±5 points ;
- mieux que « toujours 0,95 » aux 3 coûts ;
- au moins aussi bien que la règle simple de 2025 en gain moyen par marché pour au moins 2 coûts sur 3.
Si un critère est KO, propose la correction, applique-la si elle est simple, puis remesure ; si c'est toujours KO, arrête-toi avant la fusion et explique.
Tests verts, rapport rapports/copilote_etape_D3.md avec la liste « À tester par Hamza », commit, fusion dans main, push.
```

### 10.4 Quand le portail revient · Hamza
1. Rien à faire sur Railway : la mise à jour repart seule. Le lendemain, vérifier sur la page Marchés que des marchés postérieurs au 01/10/2026 apparaissent.
2. Sur le PC, dans `C:\pv\pv_travaux\site`, site local lancé et `JETON_SERVICE` défini : `python -m copilote.rejeu_recent`. Lire `rapports/copilote_rejeu_recent.md`.
3. Ouvrir les 4 prévisions figées : le bloc « Prévu / Réel » apparaît sous l'étape ③ quand leurs PV sont dans la base.

### 10.5 Ajustements après REJEU-R · Claude Code, Opus 5.5
Selon ce que montre le test sur les marchés récents : recalibrer ce qui dérive (probabilités, nombre de concurrents, taux, calibration de la chance). Prompt à écrire à partir du rapport REJEU-R.

### 10.6 Finitions · Claude Code, Haiku 5.5

```
Lis CLAUDE.md. Étape Finitions. Fais d'abord un plan court, attends mon accord, puis implémente.

1. Lance tous les tests (tests/ et tester_ao_ouverts.py) et corrige ce qui échoue.
2. Nettoyage : supprime le code mort et les fichiers temporaires du copilote (sans toucher aux bases ni aux rapports) ; vérifie que .gitignore et .dockerignore excluent toutes les bases locales et les fichiers decision_courbes_*.pkl.
3. Documentation :
   - ajoute le chantier « copilote » à BRIEF_TRAVAUX.md (architecture, pages, routes, bases, réglages : reglages.json, simulation.json, probables.json) ;
   - ajoute une section copilote à LISEZMOI_deploiement.txt (variables COPILOTE_PRIVE, COPILOTE_ACCES, MAJ_HEURE ; recalcul hebdomadaire des groupes ; commandes copilote.recalculer, copilote.suivi, copilote.rejeu_recent) ;
   - écris une page /copilote/aide, en français simple, qui explique les 6 parties de l'analyse et ce qu'il faut vérifier dans chacune.
4. Dockerfile : vérifie que le paquet copilote, ses fichiers JSON et les fichiers statiques sont copiés, et que la mémoire au démarrage reste raisonnable.
5. Page d'analyse lisible à 390 px.
6. Liste de contrôle « avant d'ouvrir le site à des clients » : COPILOTE_PRIVE=1, codes d'accès, bandeau juridique de la page des groupes, limites de requêtes.
7. Mets CLAUDE.md à jour.
Tests verts, rapport rapports/copilote_finitions.md, commit, fusion dans main, push.
```

### 10.7 Avant d'ouvrir le site à des clients · Hamza
Sur Railway : `COPILOTE_PRIVE=1` et `COPILOTE_ACCES="Hamza:code1,Client:code2"`.

### 10.8 Suivi mensuel · Hamza
Ouvrir `/copilote/suivi` (ou `python -m copilote.suivi`) : prévu comparé au réel pour chaque AO figé ou soumissionné. Si les écarts grandissent, lancer une recalibration (Claude Code, Opus).

---

## 11. Comment examiner une analyse

Sur un AO connu, dans l'ordre, en s'arrêtant à la première erreur :
1. **①** la famille et la région sont-elles justes ?
2. **②** les 10 premiers marchés similaires sont-ils du même type de travaux ?
3. **③** les sociétés habituées sont-elles en tête ? La fourchette du nombre de concurrents est-elle plausible pour cet acheteur ? Les groupes correspondent-ils au terrain ?
4. **④** les taux ressemblent-ils aux offres récentes de ces sociétés ? (taux modifiable)
5. **⑤** le prix de référence médian est-il réaliste ? Lire le scénario central.
6. **⑥** le coût utilisé est-il le bon ? Les raisons de la décision sont-elles logiques ? L'éligibilité est-elle juste ?

---

## 12. Méthode de travail avec Claude Code

- **Une étape = une session.** Taper `/clear` entre deux étapes ; `CLAUDE.md` redonne le contexte.
- **Modèles** : Opus 5.5 pour la modélisation et les statistiques (D3, ajustements REJEU-R, recalibrations) ; Sonnet 5.5 pour les pages, API et intégrations ; Haiku 5.5 pour les petites corrections, la documentation et les tests.
- Chaque prompt commence par « Fais d'abord un plan court, attends mon accord ». Chaque étape finit par un rapport `rapports/copilote_*.md`, un tableau **FEU VERT** (critères OK / KO) et une liste « À tester par Hamza ».
- **Règle d'or des mesures** : tout se règle sur 2025 et se mesure sur 2026 (ou sur les REJEU / REJEU-R), jamais sur l'année de test. Pour un marché du jour d, le moteur ne lit que les données antérieures à d.
- Claude Code ne doit jamais ouvrir les grosses bases ni les dossiers de fichiers collectés : de petites requêtes SQL suffisent.
- Commit, fusion dans `main` et push seulement quand le FEU VERT est acceptable ou que Hamza l'a accepté.

---

## 13. Glossaire

| Terme | Sens |
|---|---|
| Taux | offre ÷ estimation de l'acheteur |
| Prix de référence (P) | (moyenne des offres admises + estimation) / 2 |
| Mieux-disant | l'offre la plus proche de P par défaut |
| Foule | les offres posées autour de l'estimation (0,98–1,04 dans le modèle D2) |
| Habituée | société présente sur au moins 2 marchés de même famille chez l'acheteur en 24 mois |
| Chef de file | membre d'un groupe qui gagne quand les autres sont présents |
| Accompagnatrice | société présente lors des victoires d'un chef de file, qui gagne rarement elle-même |
| REJEU | marché passé présenté comme un AO ouvert, résultat caché, pour tester |
| REJEU-R | REJEU sur des marchés publiés après le 01/10/2026, jamais vus par le modèle |
| Prévision figée | copie de l'analyse d'un vrai AO, enregistrée pour la comparer à son PV |
| FEU VERT | tableau des critères de réussite d'une étape |
| Règle simple de 2025 | meilleur taux fixe par tranche de nombre de concurrents, appris sur 2025 |
| Gain espéré net | chance × (prix − coût) − frais fixes |
