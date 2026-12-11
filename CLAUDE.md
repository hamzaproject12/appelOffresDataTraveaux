# Copilote de soumission — site Travaux

Ce fichier est relu à chaque session. Il donne le contexte et les règles du chantier « copilote ».
Le brief historique du site reste BRIEF_TRAVAUX.md (chantiers 1 à 6) ; le copilote est le chantier 7.
**À lire aussi en début de session : COPILOTE_HISTORIQUE.md** (dossier complet : règles du jeu, décisions, résultats chiffrés
de chaque étape, prompts des étapes suivantes, méthode d'examen d'une analyse). En cas de contradiction (par ex. D2 y est
encore « non fusionnée »), l'« Avancement » ci-dessous fait foi.

## Objectif
Depuis la page /ao-ouverts, un bouton « Analyser » ouvre une page qui déroule tout le processus
pour un appel d'offres (AO), étape par étape, de façon visible et modifiable :
1. marchés similaires (score détaillé) ;
2. sociétés probables, regroupées par groupe détecté ;
3. sous-historique et taux de chaque société ;
4. simulation de l'ouverture des plis → chance de gagner selon notre prix ;
5. décision GO / À ÉTUDIER / NO-GO avec notre coût et notre marge.
Une page /copilote/groupes (visible par les visiteurs connectés) permet de chercher une société, de voir
pour chacune qui est plus présent quand elle gagne (calcul fait dans le navigateur, groupes_calcul.js) et
de donner un avis.

## Architecture décidée
- Le code du copilote vit dans le paquet `copilote/` (un module par étape). Il est branché sur
  `serveur.py` par un `APIRouter` : UNE inclusion dans serveur.py (avec ses deux fonctions de limite de
  requêtes et de journal), rien d'autre.
- Deux nouvelles bases SQLite, à part, sur le volume (/data), jamais dans l'image :
  - `copilote_calcul.db` : résultats recalculables (groupes, paires, index de similarité…).
    Peut être supprimée et reconstruite à tout moment par `python -m copilote.recalculer`.
  - `copilote_retours.db` : saisies humaines à conserver (avis sur les groupes, taux modifiés,
    profil de l'entreprise, nos soumissions) et les prévisions figées des vrais AO (table `previsions`,
    copilote/suivi.py). Jamais supprimée ni reconstruite.
  Les deux chemins (variables COPILOTE_CALCUL, COPILOTE_RETOURS) sont ajoutés au contrôle de
  séparation existant (même logique que verifier_separation_ao).
- `pv_travaux.db` est TOUJOURS ouverte en lecture seule (mode=ro). Elle est remplacée à chaque
  déploiement : rien ne doit jamais y être écrit.
- `ao_ouverts.db` est lue en lecture seule par le copilote (c'est serveur.py qui l'alimente).
- Accès, deux niveaux :
  - La page des groupes (/copilote/groupes) et ses API (/api/copilote/groupes, /societes, /societe/{cle}/liens,
    /famille, /groupe, /avis, et /api/groupes/societe/{cle}/donnees) sont visibles par tous les
    visiteurs connectés : le cookie visiteur suffit, pas de COPILOTE_ACCES. L'auteur d'un avis est le
    nom de la session visiteur ; ces routes sont comptées dans les limites de requêtes du serveur et
    journalisées avec l'adresse IP. La page porte un bandeau permanent, une balise noindex et le
    vocabulaire neutre.
  - Tout le reste du copilote (/copilote, /api/copilote/etat, similaires, acheteurs, correspondances, et
    les étapes 5 à 9) exige une authentification dédiée (variable COPILOTE_ACCES = "nom:code,nom:code"),
    en plus du cookie visiteur. Un visiteur qui n'a donné que son nom n'y accède pas.
    tests/test_acces.py fige la liste des routes ouvertes au visiteur : en ajouter une est une décision.
  - **Pendant la construction (décision du 01/11/2026)** : le code n'est exigé que si
    COPILOTE_CODE_EXIGE=1. Sans cette variable, tout le copilote est ouvert au visiteur connecté
    (cookie visiteur, limites de requêtes du serveur). On remettra le code à l'étape 9.
  - **Étape D, interrupteur COPILOTE_PRIVE (décision du 04/11/2026)** : éteint par défaut. Allumé (`COPILOTE_PRIVE=1`),
    le code COPILOTE_ACCES est exigé pour ces quatre parties seulement : page et API « notre entreprise »
    (/copilote/entreprise), API de décision (étape ⑥ de l'analyse), « J'ai soumissionné » (POST /api/copilote/soumissions),
    suivi (/copilote/suivi). Le reste du copilote ne change pas. Tests dans tests/test_etape_d.py (interrupteur éteint et allumé).
    **À activer avant d'ouvrir le site à des clients.**
  Chaque avis enregistré garde le nom de son auteur.
- Les calculs lourds et réguliers sont en Python : groupes (chaque semaine, via planificateur.py),
  similarité, sous-historiques. Le serveur renvoie un « dossier d'analyse » JSON complet.
- Le calcul « autour d'une société » (A, B, C, A ÷ B, lecture) existe aussi en deux copies :
  statique/groupes_calcul.js et copilote/autour_societe.py (pour l'étape 5), comparées sur 20 sociétés
  par tests/test_autour_societe.py.
- Les calculs interactifs sont faits dans le navigateur, en JavaScript natif : taux final pondéré,
  prix de référence, simulation, décision. Ils sont recalculés instantanément à chaque modification
  (marché similaire décoché, société retirée, taux modifié, coût saisi).
- Trois calculs existent en deux copies identiques, JavaScript (interface) et Python (backtest), chacune
  avec son fichier de cas de test commun :
  - le simulateur : statique/simulateur.js ↔ copilote/simulateur.py (tests/cas_simulation.json) ;
  - le nombre de concurrents (espérance, recalage) : statique/analyse_calcul.js ↔ copilote/probables.py
    (tests/cas_concurrents.json) ;
  - la décision et l'éligibilité : statique/decision.js ↔ copilote/decision.py + copilote/eligibilite.py
    (tests/cas_decision.json).

## Règles métier
- Taux d'une offre : r = montant / estimation. Tous les calculs se font en taux.
- Prix de référence P = (moyenne des offres admises + estimation) / 2. Le gagnant est l'offre la plus
  proche de P par défaut, sinon la plus proche par excès. Reprendre exactement la logique de
  construire_base.py (prix_de_reference, classement_commission, offres_utilisables) en l'important,
  jamais en la recopiant.
- Pièges connus (voir BRIEF_TRAVAUX.md, chantier 6) : `m.principale = 1` obligatoire ; un marché
  alloti se lit lot par lot (table lots) ; la clé d'acheteur passe par cle_acheteur(). Un AO alloti
  s'analyse lot par lot.
- Qualifications : l'AO donne {"libelle": "B.1", "classe": "3"} alors que l'historique donne
  « B.1- Travaux de terrassements routiers courants ». La comparaison se fait sur le code (B.1).
- Backtest temporel strict : pour un marché du jour d, n'utiliser que des données antérieures à d,
  y compris pour les groupes et les profils. Aucune fuite.
- Une méthode n'est gardée que si elle bat une base simple au backtest.
- Peu d'historique ⇒ rapprocher le taux de celui des sociétés comparables.
- Chaque chiffre affiché peut être expliqué : d'où il vient, sur combien de marchés.
- Pas de LLM ni d'API externe à ce stade.

## Règles juridiques (non négociables)
- Le système ne propose jamais de coordonner des prix avec d'autres soumissionnaires : ni offres de
  couverture, ni répartition de marchés, ni prix suggérés à des tiers. Un partenaire n'entre dans le
  calcul que comme groupement déclaré (une seule offre commune), sous-traitant ou fournisseur.
- Les groupes sont des faits statistiques de présence commune, pas des accusations. Vocabulaire
  neutre : « groupe de présence commune », « signal ». Jamais « entente », « collusion », « fraude ».
- Les avis demandés sont neutres : « Ces sociétés sont-elles liées (partenaires habituels, même
  dirigeant, groupement) ? Oui / Non / Je ne sais pas » + commentaire.

## Interface
- Même charte que dashboard.html et ao_ouverts.html : jetons de couleur, thème sombre, clé
  localStorage `pv-theme`, typographie. HTML + JavaScript natif, pas de framework, pas de build,
  pas de CDN. Graphiques en SVG dessinés à la main.
- Chaque étape de la page d'analyse montre : le résultat, comment il est calculé, et ce qu'on peut
  modifier. Une modification est visible (valeur d'origine barrée ou rappelée) et réversible.
- Lisible à 390 px et à 1 440 px.

## Économie de contexte (important)
- Ne jamais ouvrir pv_travaux.db, ao_ouverts.db, journal.db, *.gz, amorce.tar.gz, ni les dossiers
  extraits/, consultations/, rattrapage/, sondage*/ : interroger les bases par de petites requêtes
  SQL, lister les dossiers sans les lire.
- dashboard.html et serveur.py sont gros : chercher (grep) la partie utile et ne lire qu'elle.
- Rapports courts : chiffres, tableau, limites, prochaine étape. Pas de récit.

## Méthode de travail
- On travaille sur la branche git `copilote`. Pas de commit ni de push sans demande explicite.
- Une étape à la fois. Chaque étape se termine par :
  - les tests (tests/) qui passent, et `python tester_ao_ouverts.py` toujours vert ;
  - rapports/copilote_etape_N.md ;
  - une liste « À tester par Hamza » : ce qu'il doit ouvrir et vérifier dans l'interface.
  Ensuite, s'arrêter et attendre la validation.

## Avancement
- [x] 1 Socle   - [x] 2 Groupes (calcul)   - [x] 3 Page groupes   - [x] 4 Similarité
- [x] 3 bis AO rejoués
- [x] A Sociétés probables   - [x] A2 Habituées, nombre de concurrents, groupes en étoile (validée le 03/11/2026)
  Seuils FEU VERT de l'étape A (décision du 03/11/2026) : top 15 ≥ 30 % ; vrai gagnant dans le top 30 ≥ 40 % ;
  fourchette 80 % du nombre de concurrents entre 70 et 90 % (500 marchés de 2026). E.G.R : groupes en étoile
  gardés, sans chaînage.
- [x] C Taux de chaque société + simulation de l'ouverture des plis (validée avec C2 le 04/11/2026)
  C2 (décisions du 04/11/2026) : (b) jugé contre l'étape 4 sur les mêmes marchés ; nombre de concurrents recalé
  selon le nombre prévu ; taux fixes de comparaison choisis sur 2025 ; plancher légal (décret 2-22-431 : offre à
  plus de 20 % sous l'estimation écartée d'office) → point recommandé et zone jamais sous 0,82, avertissement
  « proche du seuil d'offre anormalement basse » sous 0,85.
- [x] D Notre entreprise et décision (04/11/2026) : livrée avec le critère du taux fixe KO (la règle bat « toujours 0,95 »
  aux 3 coûts mais pas le meilleur taux fixe de 2025) ; écart accepté par Hamza, amélioration prévue en D2 ; ligne
  « Règle simple apprise sur 2025 » dans le tableau de choix pour comparer ; rapport rapports/copilote_etape_D.md
- [x] D2 Corriger la cause du critère KO de D (validée le 19/11/2026, **deux KO acceptés**) :
  **Décision de Hamza (19/11/2026)** : D2 acceptée telle quelle et fusionnée dans `main`, les deux critères KO étant
  jugés non concluants — (1) la règle ne bat la règle fixe de 2025 qu'à 1 coût sur 3, mais les écarts des deux autres
  ne sont pas significatifs (−44 M et −60 M, bootstrap [−188 ; +47] et [−193 ; +48], P = 0,34 et 0,22 ; 76 % des
  dirhams sont portés par 10 % des marchés) ; (2) la calibration passe 8 tranches sur 10, et l'une des deux manquées
  ne compte que 2 points de mesure. Ce qui reste à corriger est l'étape D3.
  Corrigé par D2 : fidélité de la distribution 14–18 → 2,05 points, biais de la chance sur les gros marchés à 1,02
  −22 → −5 points, gain contre « toujours 0,95 » +30/+34/+87 % aux trois coûts, calibration 7 tranches sur 9 → 8 sur 10.
  Recul assumé sur deux critères de C2 (intervalle 80 % du prix de référence 0,784 → 0,656 ; erreur sur ce prix
  0,0256 → 0,0268, étape 4 : 0,0263) : il touche la fourchette affichée en ⑤, pas le classement des prix.
  Rapport : rapports/copilote_etape_D2.md (§ 7 FEU VERT, § 8 suites). Ce qui a été fait : la « foule » des offres à l'estimation
  (33,7 % des offres entre 0,995 et 1,005, gagnants sous-représentés entre 1,0005 et 1,005) est modélisée par société
  (probabilité d'offrir dans la foule, rapprochée du segment ; une offre de foule n'est pas décalée par l'effet de
  marché) ; chance recalibrée sur 1 000 marchés de 2025, nombre de tranches par validation croisée sur 2025 ;
  frais fixes de soumission dans le profil (préparation du dossier + immobilisation de la caution) et gain espéré NET ;
  point recommandé = maximum du gain net lissé, largeur réglée sur 2025.
  FEU VERT : mieux que « toujours 0,95 » aux 3 coûts (OK) ; au moins aussi bien que la « règle simple de 2025 » pour
  2 coûts sur 3 (KO, 1 sur 3) ; distribution des offres simulées fidèle à ±2 points par tranche (KO, 2,05) ;
  9 tranches de calibration sur 10 à ±5 points (KO, 8 sur 10).
  Réglages appris sur 2025 : bande de la foule 0,98–1,04 (120 classes), facteur de marché 1,0 (était 1,8), aléa de la
  part de foule 1,0, lissage du gain ±0,03, calibration à six termes (prix, prix², taille du marché), une seule tranche
  (validation croisée). Frais fixes de soumission dans le profil de l'entreprise, gain espéré NET, seuil GO en DH.
- [ ] D3 Corriger ce que D2 a laissé KO ou fait reculer, sans perdre ses gains (rapports/copilote_etape_D2.md § 8) :
  largeur de l'intervalle du prix de référence (incertitude sur le niveau, l'estimation publiée étant elle-même
  approximative) ; tranche 1,02–1,05 de la fidélité (+2,05 points, bande de foule 0,97–1,05 à réessayer) ;
  calibration des tranches de chance hautes ; critère de comparaison à la règle fixe (gain moyen par marché plutôt
  que dirhams totaux, où une cinquantaine de marchés décident de tout). Tout se règle sur 2025, se mesure sur 2026.
  S'y ajoute (11/12/2026) la pondération par la taille dans l'ancre de l'acheteur : mesurée, bonne sur le
  sous-ensemble visé, écartée parce qu'elle élargit la fourchette partout — à reprendre avec un critère qui
  pèse les gros marchés (rapports/copilote_ancre_acheteur.md).
- [x] E Sociétés à offres extrêmes (10/12/2026) : les offres posées à ~1,19 ou ~0,805 ne cherchent pas à gagner, elles
  déplacent le prix de référence. Mesuré : 14,45 % des offres sont hautes (> 1,10, niveau médian 1,1772), 2,62 % basses
  (< 0,90, médiane 0,8050, dont 44 % entre 0,8000 et 0,8051 — juste au-dessus du seuil légal) ; 57,9 % des marchés en
  contiennent au moins une. Le comportement se reproduit d'une année sur l'autre (corrélation 0,560, AUC 0,759) et une
  fenêtre de **12 mois** prédit aussi bien que tout l'historique, mieux que 6 mois. Modélisé par société (probabilité
  d'offre haute, d'offre basse, et niveau de chacune), rapprochée du niveau des marchés similaires des 12 derniers mois,
  lui-même rapproché de toute la fenêtre (poids n / (n + 300) offres). Gains : erreur sur le prix de référence
  0,0262 → 0,0234, vrai P dans l'intervalle 80 % 0,68 → 0,76 (critère repassé OK), fidélité par marché 16,57 → 4,65 pt,
  écart du point recommandé à l'optimum après coup −5,2 → −0,9 pt. **Trois critères KO** : fidélité par marché encore
  au-dessus de ±2 (4,65), fidélité cumulée 7,58 (cause : le simulateur sous-produit les soumissionnaires des gros
  marchés, 9,0 contre 18,1 réels), et « bat le taux fixe de 2025 » 1/4 au lieu de 3/4 (dominé par les marchés à 1–2
  concurrents où offrir au plancher gagne 95 % du temps). Rapport : rapports/copilote_etape_E.md (§ 7 FEU VERT, § 8 suites).
  Mesures : `python -m copilote.mesures_accompagnement {decrire|stabilite|fenetre}` et
  `python -m copilote.mesures_simulation mesurer --n 200 [--sans-extremes]`.
- [x] Ancre du nombre de concurrents conditionnée (11/12/2026) : correctif du défaut n° 1 de l'examen de l'AO
  réel 1064435 (27 concurrents probables annoncés contre ~14 réels). L'ancre de l'acheteur était la médiane
  **inconditionnelle** de ses marchés de la famille sur 3 ans ; ses marchés pèsent maintenant
  `exp(−|log(estimation du marché / de l'AO)| / a) × exp(−âge / τ)`, l'ancre est la médiane pondérée et n
  l'effectif pondéré. `a = 0` et `τ = 0` redonnent l'ancre A2 au chiffre près. Réglé sur les 600 marchés
  impairs de 2025 : **τ = 365 jours, a = 0**, k = 8, σ_h = 0,4 (erreur moyenne 5,845 → 5,817). Mesuré sur
  2026, deux échantillons de 500 marchés : erreur 5,180 → 5,174 et 5,93 → 5,83, couverture 0,846 → 0,834 et
  0,776 → 0,780. Sur l'AO 1064435 : 27 → **23 probables**, moyenne 30,6 → 26,3, fourchette [15 ; 47] → [13 ; 42].
  **Terme de taille mesuré mais NON adopté** (a = 0,35) : +6 points de couverture sur le sous-ensemble visé
  (acheteurs dont l'historique est d'une autre taille, 0,763 → 0,826) mais fourchette élargie de 1,8 à 2,5 points
  partout et erreur moyenne en recul sur un des deux échantillons. Le mécanisme reste dans le code, piloté par
  le réglage → point ouvert de D3. **À retenir : le biais dominant est inverse** — sur 500 marchés de 2026 le
  modèle sous-prévoit deux fois plus souvent qu'il ne sur-prévoit (10,2 % contre 5,2 % hors fourchette) et la
  tranche à 16 soumissionnaires et plus reste à 46 % de couverture ; l'AO 1064435 est dans la minorité
  sur-prévue, l'ancre n'est pas le levier du biais principal.
  Rapports : rapports/analyse_ao_1064435.md (l'examen, 5 défauts chiffrés) et rapports/copilote_ancre_acheteur.md.
  Mesure : `python -m copilote.mesures_probables ancre [--cache fichier.pkl]`.
- [ ] Finitions et déploiement (remettre COPILOTE_CODE_EXIGE et COPILOTE_PRIVE, page d'analyse à 390 px, journal)
(Cocher ici à la fin de chaque étape validée.)
