"""Étape C : réglage des taux (2025) et backtest de la simulation (2026, AO REJEU, REJEU-R).

    python -m copilote.mesures_simulation ajuster [--n 300]     réglages des taux → copilote/simulation.json
    python -m copilote.mesures_simulation foule [--n 150]       étape D2 : bande de la foule, facteur de marché,
                                                                 échelle de la forme et dispersion de la part de
                                                                 foule, choisis sur 2025 → simulation.json
    python -m copilote.mesures_simulation mesurer [--n 500]     500 marchés de 2026 (graine 1, ceux de A2)
    python -m copilote.mesures_simulation rejeux                les 20 AO REJEU (par l'API interne)
    python -m copilote.mesures_simulation tout                  mesurer + rejeux → rapports/copilote_etape_C2_mesures.json
    python -m copilote.mesures_simulation mesurer --annee 2025 --facteur f --courbes c.pkl
                                                                 2025 sans calibration (courbes brutes gardées)
    python -m copilote.mesures_simulation calibrer --courbes c.pkl --facteur f
                                                                 calibration logistique et taux fixes de 2025
                                                                 → section « simulation » de simulation.json

Sans fuite : pour un marché du jour d, l'historique visible s'arrête la veille (Memoire.coupe), les similaires
sont datés avant d, l'idf de l'index n'a vu que les années d'avant, les réglages viennent de l'année d'avant.
L'effet de marché est mesuré sur les unités d'avant le début du mois de la coupure.

Mesures (la vérité : les offres réellement déposées, jamais vues par le moteur) :
  a) le vrai prix de référence (sans notre offre) dans l'intervalle 80 % simulé ;
  b) l'écart absolu de la médiane simulée au vrai prix de référence, comparé à la méthode de l'étape 4
     (médiane des prix de référence des 20 marchés les plus similaires) sur les mêmes marchés ;
  c) calibration : la chance annoncée pour x = 0,85 … 1,10 et au point recommandé, contre le résultat réel de
     notre offre fictive insérée parmi les vraies offres (donnees.rejouer_attribution, règle de construire_base) ;
  e) fidélité de la distribution (étape D2) : la part des offres SIMULÉES et la part des offres RÉELLES dans
     chaque tranche de taux (les tranches de la foule : 0,995–0,9995, 0,9995–1,0005, 1,0005–1,005…), mises
     en commun sur tous les marchés mesurés. Critère : ±2 points par tranche.
  d) victoires au point recommandé, contre le meilleur taux fixe de chaque tranche de nombre d'offres CHOISI SUR
     2025 puis appliqué tel quel (étape C2), et contre l'offre fixe à 0,95. Le meilleur taux choisi après coup sur
     les marchés mesurés n'est donné qu'à titre d'information (borne haute). Taux fixes et point recommandé
     jamais sous le plancher (0,82).
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from contextlib import closing

import numpy as np

from . import accompagnement, analyse, bases, config, mesures_probables as mp, probables, reglages, rejeu, simulateur, taux
from .donnees import CLE_FICTIVE, TRANCHES, rejouer_attribution, tranche_de

SORTIE = config.RAPPORTS / "copilote_etape_C2_mesures.json"
# Étape D2 : les tranches de taux de la mesure de fidélité (bornes hautes exclues, la dernière ouverte).
TRANCHES_TAUX = (0.90, 0.95, 0.98, 0.995, 0.9995, 1.0005, 1.005, 1.02, 1.05, 1.10)
CLES_CALIBRATION = ("bornes", "a", "b", "g", "h", "e", "f")
SCENARIOS_FIDELITE = 400                 # scénarios rejoués par marché pour la distribution des offres simulées
ECART_FIDELITE = 2.0                     # points de pourcentage admis par tranche
X_CALIBRATION = (0.85, 0.90, 0.95, 1.00, 1.05, 1.10)
FIXES = [round((3200 + 10 * k) / 4000, 4) for k in range(161)]      # 0,80 à 1,20 par 0,0025
TIERS_CALIBRATION = 3                    # tranches de nombre prévu de la calibration logistique : les tiers de 2025
N_ETAPE4 = 20
MIN_COMPARABLES = 5


# --------------------------------------------------------------------------- un marché du backtest

def _contexte(m, mem, i, r0):
    c = m.corpus
    cible = mp.cible_du_marche(m, i)
    comp = m.composantes(cible, r0)
    notes = m.noter(comp, r0["poids"])
    retenus = m.meilleurs(notes, mp.N_SIMILAIRES)
    ctx = analyse.contexte(mem, mp._veille(c.unites[i].date), int(c.jour[i]), cible, m, notes, comp, retenus)
    return ctx, comp, notes


def etape4(m, notes, k: int) -> float:
    """La méthode de l'étape 4 : médiane des prix de référence (taux) des 20 plus similaires, sinon médiane
    globale des marchés antérieurs."""
    ref_k = m.corpus.ref_taux[:k]
    idx = m.meilleurs(notes, N_ETAPE4)
    if len(idx) >= MIN_COMPARABLES:
        return float(np.median(ref_k[idx]))
    return float(np.median(ref_k))


def dossier_leger(mem, ctx, comp, m, r0, coefs, ref: str, lot, estimation, rtaux=None,
                  limite: str | None = None, extremes: bool = True) -> dict:
    """Ce dont simulateur.modele a besoin, sans passer par l'API (mêmes fonctions que analyse.analyser).

    `extremes` : étape E (sociétés à offres extrêmes). False pour mesurer l'avant / après."""
    a = probables.analyser(mem, ctx, coefs)
    tx = taux.calculer(mem, ctx, a["candidats"], a["groupes"], moteur=m, composantes=comp, poids=r0["poids"],
                       reglages=rtaux)
    cands = [{"cle": c["cle"], "nom": c.get("nom") or c["cle"], "p": round(float(c["p"]), 4),
              "eviction": {"p": round(float(c["eviction"]["p"]), 4), "global": round(float(c["eviction"]["global"]), 4)}}
             for c in a["candidats"]]
    conc = a["concurrents"]
    return {"ao": {"ref_annonce": ref, "lot": lot, "estimation": estimation},
            "probables": {"candidats": cands},
            "concurrents": {"decalage": round(float(conc["decalage"]), 4), "dispersion": round(float(conc["dispersion"]), 4),
                            "lambda": round(float(conc["lambda"]), 4),
                            "decalage_base": round(float(conc["decalage_base"]), 4),
                            "dispersion_base": round(float(conc["dispersion_base"]), 4),
                            "recalage": conc.get("recalage")},
            "taux": analyse.rendre_taux(tx),
            "extremes": (accompagnement.calculer(mem, ctx, a["candidats"], limite,
                                                 [s.unite for s in ctx.similaires]) if extremes else None)}


def verite_unite(u) -> dict | None:
    """Vrai prix de référence (taux) et, pour un marché attribué, notre offre fictive à chaque x."""
    a = rejouer_attribution(u)
    if not u.estimation or a.reference is None:
        return None
    v = {"p": a.reference / u.estimation, "nb_offres": a.nb_offres, "tranche": tranche_de(a.nb_offres),
         "estimation": u.estimation, "attribue": bool(u.cle_gagnant)}
    if v["attribue"]:
        v["gagne"] = lambda x: rejouer_attribution(u, x).cle_gagnant == CLE_FICTIVE
    return v


def mesurer_un(sortie: dict, v: dict, base4: float | None) -> dict:
    pr = sortie["prix_reference"]
    ligne = {"p_vrai": v["p"], "estimation": v.get("estimation"), "p_mediane": pr["mediane"],
             "q10": pr["q10"], "q90": pr["q90"],
             "dans80": pr["q10"] is not None and pr["q10"] <= v["p"] <= pr["q90"],
             "erreur": None if pr["mediane"] is None else abs(pr["mediane"] - v["p"]),
             "erreur_etape4": None if base4 is None else abs(base4 - v["p"]),
             "nb_offres": v["nb_offres"], "tranche": v["tranche"], "offres_simulees": sortie["offres_moyennes"],
             "nombre_prevu": sortie.get("nombre_prevu"), "zone": sortie["zone"], "attribue": v["attribue"]}
    if v["attribue"]:
        xs = sortie["grille"]
        cal = []
        for x in X_CALIBRATION:
            j = int(round((x - xs[0]) / (xs[1] - xs[0])))
            cal.append((x, sortie["chance"][j], v["gagne"](x)))
        z = sortie["zone"]
        if z:
            ligne["x_rec"] = z["x"]
            ligne["chance_rec"] = z["chance"]
            ligne["gagne_rec"] = v["gagne"](z["x"])
            cal.append(("rec", z["chance"], ligne["gagne_rec"]))
        ligne["calibration"] = cal
        ligne["fixes"] = [v["gagne"](x) for x in FIXES]
        ligne["courbe"] = sortie["chance"]                                   # pour les essais hors ligne
        ligne["courbe_brute"] = sortie["chance_brute"]                       # pour la calibration (2025)
        ligne["gagne_grille"] = [v["gagne"](x) for x in xs]
    return ligne


# --------------------------------------------------------------------------- fidélité de la distribution (D2)

def libelles_tranches() -> list[str]:
    bornes = (None,) + TRANCHES_TAUX + (None,)
    sortie = []
    for de, a in zip(bornes[:-1], bornes[1:]):
        if de is None:
            sortie.append(f"moins de {TRANCHES_TAUX[0]:g}")
        elif a is None:
            sortie.append(f"{de:g} et plus")
        else:
            sortie.append(f"{de:g} à {a:g}")
    return sortie


def classe_taux(t: float) -> int:
    k = 0
    while k < len(TRANCHES_TAUX) and t >= TRANCHES_TAUX[k]:
        k += 1
    return k


def distribution(valeurs) -> list[int]:
    h = [0] * (len(TRANCHES_TAUX) + 1)
    for v in valeurs:
        h[classe_taux(float(v))] += 1
    return h


def offres_reelles(u) -> list[float]:
    """Les taux des offres réellement admises du marché (celles qui font le prix de référence)."""
    from construire_base import offres_du_marche
    if not u.estimation:
        return []
    return [v / u.estimation for v in offres_du_marche(u.concurrents)[0] if v]


def offres_simulees(mo: dict, scenarios: int = SCENARIOS_FIDELITE) -> list[float]:
    """Les taux de toutes les offres admises de `scenarios` scénarios rejoués (graine décalée : la courbe du
    marché, elle, ne change pas)."""
    pret = simulateur.preparer(mo)
    g = simulateur.Generateur((int(mo["graine"]) + 1) & simulateur.M32)
    sortie = []
    for _ in range(scenarios):
        sortie += simulateur._scenario(g, pret)[0]
    return sortie


def ajouter_fidelite(ligne: dict, mo: dict, u, scenarios: int = SCENARIOS_FIDELITE) -> None:
    ligne["tranches_reelles"] = distribution(offres_reelles(u))
    ligne["tranches_simulees"] = distribution(offres_simulees(mo, scenarios))


def fidelite(lignes: list[dict]) -> list[dict]:
    """Part des offres par tranche, simulées contre réelles.

    Deux lectures : toutes les offres mises en commun (`part_simulee`, `ecart_points` : c'est le critère FEU VERT),
    et chaque MARCHÉ comptant pour un (`..._par_marche` : moyenne des parts de chaque marché). La seconde ne mélange
    pas l'erreur sur le NOMBRE de concurrents à l'erreur sur la distribution des taux — un marché où la simulation
    attend 6 offres et où il n'y en a eu qu'une pèse 2 000 offres simulées contre une réelle dans la première."""
    av = [l for l in lignes if l.get("tranches_reelles") and l.get("tranches_simulees")]
    if not av:
        return []
    n = len(TRANCHES_TAUX) + 1
    sim = [sum(l["tranches_simulees"][k] for l in av) for k in range(n)]
    reel = [sum(l["tranches_reelles"][k] for l in av) for k in range(n)]
    ts, tr = sum(sim) or 1, sum(reel) or 1
    parts_s, parts_r = [], []
    for l in av:
        a_s, a_r = sum(l["tranches_simulees"]) or 1, sum(l["tranches_reelles"]) or 1
        parts_s.append([v / a_s for v in l["tranches_simulees"]])
        parts_r.append([v / a_r for v in l["tranches_reelles"]])
    sortie = []
    for k, nom in enumerate(libelles_tranches()):
        ps, pr = sim[k] / ts, reel[k] / tr
        ms_ = float(np.mean([p[k] for p in parts_s]))
        mr = float(np.mean([p[k] for p in parts_r]))
        sortie.append({"tranche": nom, "offres_simulees": sim[k], "offres_reelles": reel[k],
                       "part_simulee": _pct(ps), "part_reelle": _pct(pr),
                       "ecart_points": round(100 * (ps - pr), 2),
                       "part_simulee_par_marche": _pct(ms_), "part_reelle_par_marche": _pct(mr),
                       "ecart_points_par_marche": round(100 * (ms_ - mr), 2)})
    return sortie


# --------------------------------------------------------------------------- résumé

def _pct(v):
    return None if v is None else round(float(v), 4)


def fixes_admis(plancher: float = simulateur.PLANCHER) -> list[int]:
    """Les indices des taux fixes au moins égaux au plancher."""
    return [k for k, x in enumerate(FIXES) if x >= plancher - 1e-12]


def meilleurs_fixes(lignes: list[dict], plancher: float = simulateur.PLANCHER) -> dict:
    """Pour chaque tranche de nombre d'offres (et « tout ») : le taux fixe, au moins égal au plancher, qui gagne
    le plus souvent sur ces marchés."""
    admis = fixes_admis(plancher)
    sortie = {}
    for nom, _, _ in TRANCHES + [("tout", 0, 0)]:
        sous = [l for l in lignes if "fixes" in l and (nom == "tout" or l["tranche"] == nom)]
        if not sous:
            continue
        fix = np.mean([[l["fixes"][k] for k in admis] for l in sous], axis=0)
        jb = int(np.argmax(fix))
        sortie[nom] = {"taux": FIXES[admis[jb]], "victoires": _pct(fix[jb]), "n": len(sous)}
    return sortie


def resumer(lignes: list[dict], fixes_2025: dict | None = None) -> dict:
    ok = [l for l in lignes if l["p_mediane"] is not None]
    att = [l for l in ok if l["attribue"] and "calibration" in l]
    sortie = {
        "n": len(lignes), "avec_reference": len(ok), "attribues": len(att),
        "dans80": _pct(np.mean([l["dans80"] for l in ok])) if ok else None,
        "sous80": _pct(np.mean([l["p_vrai"] < l["q10"] for l in ok])) if ok else None,
        "sur80": _pct(np.mean([l["p_vrai"] > l["q90"] for l in ok])) if ok else None,
        "largeur80": _pct(np.mean([l["q90"] - l["q10"] for l in ok])) if ok else None,
        "mae": _pct(np.mean([l["erreur"] for l in ok])) if ok else None,
        "erreur_mediane": _pct(np.median([l["erreur"] for l in ok])) if ok else None,
        "mae_etape4": _pct(np.mean([l["erreur_etape4"] for l in ok if l["erreur_etape4"] is not None])) if ok else None,
        "erreur_mediane_etape4": _pct(np.median([l["erreur_etape4"] for l in ok if l["erreur_etape4"] is not None])) if ok else None,
    }
    # c) calibration par tranche de 10 points de chance annoncée
    cal = [(c, g) for l in att for _, c, g in l["calibration"]]
    blocs = []
    for k in range(10):
        de, a = k / 10, (k + 1) / 10
        x = [(c, g) for c, g in cal if de <= c < a or (k == 9 and c == 1.0)]
        if x:
            blocs.append({"de": de, "a": a, "n": len(x), "annoncee": _pct(np.mean([c for c, _ in x])),
                          "reelle": _pct(np.mean([g for _, g in x])),
                          "ecart_points": round(float(100 * (np.mean([c for c, _ in x]) - np.mean([g for _, g in x]))), 1)})
    sortie["calibration"] = blocs
    rec = [(c, g) for l in att for x, c, g in l["calibration"] if x == "rec"]
    sortie["calibration_rec"] = {"n": len(rec), "annoncee": _pct(np.mean([c for c, _ in rec])) if rec else None,
                                 "reelle": _pct(np.mean([g for _, g in rec])) if rec else None}
    # d) zone recommandée contre taux fixes, par tranche : le taux fixe choisi sur 2025 (appliqué tel quel), 0,95,
    #    et, pour information, le meilleur choisi après coup sur ces marchés (borne haute)
    fixes_2025 = fixes_2025 if fixes_2025 is not None else (taux.charger_simulation().get("fixes_2025") or {})
    apres = meilleurs_fixes(att)
    tranches = {}
    for nom, _, _ in TRANCHES + [("tout", 0, 0)]:
        sous = [l for l in att if "gagne_rec" in l and (nom == "tout" or l["tranche"] == nom)]
        if not sous:
            tranches[nom] = {"n": 0}
            continue
        fix = np.mean([l["fixes"] for l in sous], axis=0)
        x25 = (fixes_2025.get(nom) or {}).get("taux")
        if nom == "tout":                    # chaque marché au taux de 2025 de sa tranche
            v25 = [l["fixes"][FIXES.index((fixes_2025.get(l["tranche"]) or {}).get("taux"))] for l in sous
                   if (fixes_2025.get(l["tranche"]) or {}).get("taux") in FIXES]
            v25 = _pct(np.mean(v25)) if len(v25) == len(sous) else None
            x25 = "par tranche" if v25 is not None else None
        else:
            v25 = _pct(fix[FIXES.index(x25)]) if x25 in FIXES else None
        tranches[nom] = {"n": len(sous), "zone": _pct(np.mean([l["gagne_rec"] for l in sous])),
                         "chance_annoncee": _pct(np.mean([l["chance_rec"] for l in sous])),
                         "x_rec_median": _pct(np.median([l["x_rec"] for l in sous])),
                         "fixe_2025": x25, "victoires_fixe_2025": v25,
                         "fixe_095": _pct(fix[FIXES.index(0.95)]),
                         "apres_coup": (apres.get(nom) or {}).get("taux"),
                         "victoires_apres_coup": (apres.get(nom) or {}).get("victoires")}
    sortie["zone_contre_fixes"] = tranches
    # par tranche de nombre prévu : nombre simulé et nombre réel (le tri par nombre RÉEL exagère l'écart)
    prev = []
    for de, a in ((0, 3), (3, 5), (5, 8), (8, 12), (12, 1e9)):
        sous = [l for l in ok if l.get("nombre_prevu") is not None and de <= l["offres_simulees"] < a]
        if sous:
            prev.append({"de": de, "a": None if a >= 1e9 else a, "n": len(sous),
                         "offres_simulees": round(float(np.mean([l["offres_simulees"] for l in sous])), 2),
                         "offres_reelles": round(float(np.mean([l["nb_offres"] for l in sous])), 2),
                         "reelles_mediane": float(np.median([l["nb_offres"] for l in sous]))})
    sortie["nombre_par_simule"] = prev
    reel = []
    for nom, _, _ in TRANCHES:
        sous = [l for l in ok if l["tranche"] == nom]
        if sous:
            reel.append({"tranche": nom, "n": len(sous),
                         "offres_simulees": round(float(np.mean([l["offres_simulees"] for l in sous])), 2),
                         "offres_reelles": round(float(np.mean([l["nb_offres"] for l in sous])), 2)})
    sortie["nombre_par_reel"] = reel
    sortie["fidelite"] = fidelite(lignes)
    sortie["feu_vert"] = feu_vert(sortie)
    return sortie


def feu_vert(r: dict) -> dict:
    """Les critères FEU VERT de l'étape C2 (le dernier, à moins de 10 points, se lit sur les AO REJEU)."""
    cal = r.get("calibration") or []
    z = r.get("zone_contre_fixes") or {}
    t4 = [t for t in ("1-2", "3-4", "5-7", "8+") if (z.get(t) or {}).get("n")]
    battues = [t for t in t4 if z[t].get("victoires_fixe_2025") is not None and z[t]["zone"] >= z[t]["victoires_fixe_2025"]]
    tout = z.get("tout") or {}
    rec = r.get("calibration_rec") or {}
    ecart_rec = None if rec.get("annoncee") is None else round(100 * (rec["annoncee"] - rec["reelle"]), 1)
    ok_c = int(sum(bool(abs(b["ecart_points"]) <= 5) for b in cal))
    fid = r.get("fidelite") or []
    pire = max((abs(b["ecart_points"]) for b in fid), default=None)
    pire_m = max((abs(b.get("ecart_points_par_marche") or 0.0) for b in fid), default=None)
    return {k: (bool(v) if isinstance(v, (bool, np.bool_)) else v) for k, v in {
        "e_fidelite_pire_ecart": pire,
        "e_fidelite": bool(fid) and pire <= ECART_FIDELITE,
        "e_fidelite_pire_ecart_par_marche": pire_m,
        "e_fidelite_par_marche": bool(fid) and pire_m <= ECART_FIDELITE,
        "a_dans80": r.get("dans80") is not None and 0.70 <= r["dans80"] <= 0.90,
        "b_ecart": r.get("mae") is not None and r.get("mae_etape4") is not None and r["mae"] <= r["mae_etape4"],
        "c_tranches_ok": ok_c, "c_tranches": len(cal),
        "c_calibration": len(cal) > 0 and ok_c >= len(cal) - 1,
        "d_tranches_battues": len(battues), "d_tranches": len(t4),
        "d_zone": tout.get("victoires_fixe_2025") is not None and tout["zone"] >= tout["victoires_fixe_2025"]
        and len(battues) >= min(3, len(t4)),
        "ecart_point_recommande": None if ecart_rec is None else float(ecart_rec),
        "rejeu_moins_de_10_points": ecart_rec is not None and abs(ecart_rec) < 10,
    }.items()}


def _rendu(lignes: list[dict]) -> dict:
    return {"resume": resumer(lignes),
            "lignes": [{k: v for k, v in l.items() if k not in ("fixes", "courbe", "courbe_brute", "gagne_grille")}
                       for l in lignes]}


def garder_courbes(chemin: str, **jeux) -> None:
    """Les courbes et les victoires réelles sur toute la grille (essais de règles de zone sans tout relancer)."""
    import pickle
    with open(chemin, "wb") as f:
        pickle.dump({nom: [{k: l.get(k) for k in ("courbe", "courbe_brute", "gagne_grille", "fixes", "tranche",
                                                  "nb_offres", "nombre_prevu", "identifiant", "estimation")}
                           for l in lignes if "courbe" in l] for nom, lignes in jeux.items()}, f)


# --------------------------------------------------------------------------- réglage de la foule (D2, sur 2025)

# La grille du réglage de la foule (étape D2). Une exploration plus large (3 facteurs, échelle 0 et 1, cinq
# dispersions) a montré que l'échelle de la forme ne change presque rien (0,1 point de fidélité) et que le facteur
# 1,4 est toujours entre 1,0 et 1,8 : la grille gardée est celle qui décide, pour que la commande reste courte.
BANDES = ((0.995, 1.005), (0.99, 1.03), (0.98, 1.04), (0.97, 1.05))
FACTEURS = (1.0, 1.8)
ECHELLES = (1.0,)
DISPERSIONS = (0.0, 1.0, 1.5)
PAS_FOULE = 0.0005                       # largeur d'une classe de la foule


def _modeles_annee(annee: str, n: int, graine: int, rtaux: dict | None):
    """Les modèles de n marchés (hors échantillon d'ajustement), les vraies offres et le vrai prix de référence.
    Sans la vérité par taux (gagne_grille) : c'est la partie chère, et elle ne sert pas à la fidélité."""
    r0 = reglages.charger()
    coefs = probables.charger_coefficients()
    m = mp.moteur_annee(annee, sauver=True)
    mem = probables.memoire(bases.historique, bases.chemin_historique())
    sortie = []
    for i in mp.indices_simulation(m, annee, n, graine):
        u = m.corpus.unites[i]
        v = verite_unite(u)
        if v is None:
            continue
        ctx, comp, _ = _contexte(m, mem, i, r0)
        d = dossier_leger(mem, ctx, comp, m, r0, coefs, u.ref, u.lot, u.estimation, rtaux)
        mo = simulateur.modele(d, reglages={"facteur_marche": 1.0, "calibration": None, "forme_echelle": 1.0})
        sortie.append({"modele": mo, "offres_reelles": offres_reelles(u), "p_vrai": v["p"]})
    return sortie


def _essai_foule(modeles: list[dict], facteur: float, echelle: float, dispersion: float, scenarios: int) -> dict:
    """Fidélité de la distribution, couverture et erreur du prix de référence pour un jeu de réglages."""
    n = len(TRANCHES_TAUX) + 1
    sim = [0] * n
    reel = [0] * n
    dedans, erreurs, largeurs = [], [], []
    for l in modeles:
        mo = json.loads(json.dumps(l["modele"]))
        mo["marche"]["sigma"] *= facteur
        if mo.get("forme"):
            mo["forme"]["echelle"] = echelle
        if mo.get("foule"):
            mo["foule"]["dispersion"] = dispersion
        for k, v in enumerate(distribution(offres_simulees(mo, scenarios))):
            sim[k] += v
        for k, v in enumerate(distribution(l["offres_reelles"])):
            reel[k] += v
        pret = simulateur.preparer(mo)
        g = simulateur.Generateur((int(mo["graine"]) + 7) & simulateur.M32)
        refs = sorted(p for p in (simulateur.reference_sans(simulateur._scenario(g, pret)[0])
                                  for _ in range(scenarios)) if p is not None)
        if refs:
            q10, q90 = simulateur.quantile(refs, 0.1), simulateur.quantile(refs, 0.9)
            dedans.append(q10 <= l["p_vrai"] <= q90)
            largeurs.append(q90 - q10)
            erreurs.append(abs(simulateur.quantile(refs, 0.5) - l["p_vrai"]))
    ts, tr = sum(sim) or 1, sum(reel) or 1
    ec = [100 * (sim[k] / ts - reel[k] / tr) for k in range(n)]
    return {"facteur_marche": facteur, "forme_echelle": echelle, "foule_dispersion": dispersion,
            "pire_ecart": round(max(abs(e) for e in ec), 2), "somme_ecarts": round(sum(abs(e) for e in ec), 2),
            "dans80": _pct(np.mean(dedans)) if dedans else None,
            "largeur80": _pct(np.mean(largeurs)) if largeurs else None,
            "mae": _pct(np.mean(erreurs)) if erreurs else None,
            "ecarts_points": [round(e, 2) for e in ec]}


def _cle_choix(e: dict) -> tuple:
    """L'ordre du choix : la fidélité d'abord (±2 points), puis l'intervalle 80 % entre 70 et 90 % (critère (a)
    de C2), puis l'erreur sur le prix de référence, puis le pire écart."""
    dans = e["dans80"] or 0.0
    return (e["pire_ecart"] > ECART_FIDELITE, not (0.70 <= dans <= 0.90), e["mae"] or 9.9, e["pire_ecart"])


def regler_foule(n: int = 150, annee: str = "2025", graine: int = 13, scenarios: int = 300,
                 ecrire: bool = True) -> dict:
    """Choisit sur 2025 (hors échantillon) la bande de la foule, le facteur de l'effet de marché, l'échelle de la
    forme et la dispersion de la part de foule, et les écrit dans copilote/simulation.json."""
    t0 = time.time()
    essais = []
    for bas, haut in BANDES:
        rt = {**taux.charger_reglages(), "foule_bas": bas, "foule_haut": haut,
              "foule_classes": int(round((haut - bas) / PAS_FOULE))}
        modeles = _modeles_annee(annee, n, graine, rt)
        print(f"  bande {bas} a {haut} : {len(modeles)} marches ({time.time() - t0:.0f} s)", flush=True)
        for facteur in FACTEURS:
            for echelle in ECHELLES:
                for dispersion in DISPERSIONS:
                    e = {"bande": [bas, haut], **_essai_foule(modeles, facteur, echelle, dispersion, scenarios)}
                    essais.append(e)
                    print(f"    f={facteur} w={echelle} nu={dispersion} : pire {e['pire_ecart']:.2f} "
                          f"dans80 {e['dans80']} mae {e['mae']}", flush=True)
    choix = min(essais, key=_cle_choix)
    sortie = {"choix": choix, "essais": essais, "marches": n, "annee": annee, "duree_s": round(time.time() - t0)}
    if ecrire:
        with open(taux.FICHIER, encoding="utf-8") as f:
            tout = json.load(f)
        bas, haut = choix["bande"]
        tout.setdefault("taux", {}).update(foule_bas=bas, foule_haut=haut,
                                           foule_classes=int(round((haut - bas) / PAS_FOULE)))
        sim = tout.setdefault("simulation", {})
        sim["facteur_marche"] = choix["facteur_marche"]
        sim["forme_echelle"] = choix["forme_echelle"]
        sim["foule_dispersion"] = choix["foule_dispersion"]
        sim["foule_reglee"] = {"annee": annee, "marches": n, "pire_ecart_points": choix["pire_ecart"],
                               "dans80": choix["dans80"], "mae": choix["mae"],
                               "appris_jusqu_au": f"{annee}-12-31"}
        with open(taux.FICHIER, "w", encoding="utf-8") as f:
            json.dump(tout, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return sortie


# --------------------------------------------------------------------------- backtest

def mesurer(annee: str = "2026", n: int = 500, graine: int = 1, rtaux: dict | None = None,
            coefs: dict | None = None, scenarios: int = simulateur.SCENARIOS, rsim: dict | None = None,
            hors_echantillon: bool = False, extremes: bool = True) -> dict:
    """`hors_echantillon` (2025, étape C2) : marchés pris hors des échantillons d'ajustement de A2 et du recalage
    du nombre (mesures_probables.indices_simulation)."""
    r0 = reglages.charger()
    coefs = coefs or probables.charger_coefficients()
    m = mp.moteur_annee(annee, sauver=True)
    mem = probables.memoire(bases.historique, bases.chemin_historique())
    lignes = []
    t0 = time.time()
    indices = mp.indices_simulation(m, annee, n, graine) if hors_echantillon else mp.cibles(m, annee, n, graine)
    for k, i in enumerate(indices):
        u = m.corpus.unites[i]
        v = verite_unite(u)
        if v is None:
            continue
        ctx, comp, notes = _contexte(m, mem, i, r0)
        d = dossier_leger(mem, ctx, comp, m, r0, coefs, u.ref, u.lot, u.estimation, rtaux,
                          limite=u.date, extremes=extremes)
        mo = simulateur.modele(d, scenarios=scenarios, reglages=rsim)
        s = simulateur.simuler(mo, central=False)
        x = mesurer_un(s, v, etape4(m, notes, m.corpus.avant(int(m.corpus.jour[i]))))
        ajouter_fidelite(x, mo, u)
        x.update(identifiant=u.identifiant, groupes=len(mo["groupes"]), societes=len(mo["societes"]))
        lignes.append(x)
        if k % 25 == 0:
            print(f"  mesurer {k} ({time.time() - t0:.0f} s)", flush=True)
    return {"annee": annee, "graine": graine, "hors_echantillon": hors_echantillon, "duree_s": round(time.time() - t0),
            **_rendu(lignes), "_lignes": lignes}


def rejeux(prefixe: str = "REJEU-", exclure: str | None = "REJEU-R", ouvrir_ao=None,
           scenarios: int = simulateur.SCENARIOS) -> dict:
    """Les AO rejoués, par l'API interne (analyse.analyser) : la même chose que la page."""
    from . import verite_rejeu
    mem = probables.memoire(bases.historique, bases.chemin_historique())
    par_id = {u.identifiant: u for u in mem.unites}
    lignes, erreurs = [], []
    with closing(bases.calcul()) as calc, closing(bases.retours()) as ret, \
            closing((ouvrir_ao or bases.ao_ouverts)()) as ao:
        refs = [r[0] for r in calc.execute("SELECT ref_annonce FROM rejeu_ao ORDER BY ref_annonce")
                if r[0].startswith(prefixe) and not (exclure and r[0].startswith(exclure))]
        for ref in refs:
            lots = [r[0] for r in ao.execute("SELECT lot FROM appels_lots WHERE ref_annonce = ? ORDER BY rowid", (ref,))]
            for lot in lots or [None]:
                vr = verite_rejeu.pour_lot(calc, ref, lot)
                u = None if vr is None else par_id.get(
                    vr["ref_reel"] if not vr["lot"] else f"{vr['ref_reel']}#{vr['lot']}")
                v = None if u is None else verite_unite(u)
                if v is None:
                    erreurs.append({"ref": ref, "lot": lot, "erreur": "vérité absente ou sans prix de référence"})
                    continue
                try:
                    d = analyse.analyser(ref, lot, ouvrir_historique=bases.historique,
                                         chemin_historique=bases.chemin_historique(), ao=ao, calc=calc, ret=ret)
                except Exception as e:                      # noqa: BLE001 : on note et on continue
                    erreurs.append({"ref": ref, "lot": lot, "erreur": f"{type(e).__name__}: {e}"})
                    continue
                mo = d["simulation"]["modele"]
                if scenarios != mo["scenarios"]:
                    mo = {**mo, "scenarios": scenarios}
                s = simulateur.simuler(mo, central=False)
                med4 = d["resume_similaires"].get("mediane")
                x = mesurer_un(s, v, med4)
                ajouter_fidelite(x, mo, u)
                x.update(ref=ref, lot=lot, identifiant=u.identifiant, groupes=len(mo["groupes"]))
                lignes.append(x)
                print(f"  {ref} lot {lot or '-'} : P vrai {v['p']:.3f}, médiane {s['prix_reference']['mediane']:.3f} "
                      f"[{s['prix_reference']['q10']:.3f} ; {s['prix_reference']['q90']:.3f}], zone "
                      f"{(s['zone'] or {}).get('x')}, gagnée {x.get('gagne_rec')}", flush=True)
    return {**_rendu(lignes), "erreurs": erreurs, "_lignes": lignes}


# --------------------------------------------------------------------------- réglage des taux (2025)

def _lignes_taux(annee: str, n: int, graine: int) -> list[dict]:
    """Pour chaque vrai soumissionnaire de n marchés : son vrai taux, ses offres passées (taux, similarité,
    âge, chez l'acheteur) et le segment de l'AO."""
    r0 = reglages.charger()
    rt = taux.charger_reglages()
    m = mp.moteur_annee(annee, sauver=False)
    mem = probables.memoire(bases.historique, bases.chemin_historique())
    offres = taux._offres_societe(mem)
    sortie = []
    t0 = time.time()
    for k, i in enumerate(mp.cibles(m, annee, n, graine)):
        u = m.corpus.unites[i]
        ctx, comp, _ = _contexte(m, mem, i, r0)
        sims = taux.Similarites(m, comp, r0["poids"])
        seg = taux.segment(mem, ctx, rt)
        vus = set()
        for c in u.concurrents:
            cle, t = c["cle"], c.get("taux")
            if not cle or cle in vus or not t or not (rt["taux_min"] <= t <= rt["taux_max"]):
                continue
            vus.add(cle)
            rows = []
            for j, tj in offres.get(cle, []):
                if j >= ctx.n:
                    break
                if rt["taux_min"] <= tj <= rt["taux_max"]:
                    uj = mem.unites[j]
                    rows.append((tj, max(sims.note(uj), 1.0) / 100.0, max(0, ctx.jour - mem.jours[j]),
                                 float(bases.cle_acheteur(uj.acheteur) in ctx.acheteur_cles)))
            sortie.append({"vrai": float(t), "rows": np.array(rows) if rows else np.zeros((0, 4)),
                           "seg_mu": seg["moyenne"], "seg_sigma": seg["sigma"], "marche": u.identifiant})
        if k % 50 == 0:
            print(f"  lignes {k} ({time.time() - t0:.0f} s)", flush=True)
    return sortie


def _evaluer(lignes: list[dict], g: float, h: float, b: float, km: float, ks: float, f: float) -> dict:
    err, dedans, base = [], [], []
    for l in lignes:
        R = l["rows"]
        if len(R):
            w = R[:, 1] ** g * 0.5 ** (R[:, 2] / h) * (1 + b * R[:, 3])
            sw = w.sum()
            mb = float((w * R[:, 0]).sum() / sw)
            vb = float((w * (R[:, 0] - mb) ** 2).sum() / sw)
            ne = float(sw * sw / (w * w).sum())
            if ne > 1:
                vb *= ne / (ne - 1)
            mu = (ne * mb + km * l["seg_mu"]) / (ne + km)
            var = (ne * vb + ks * l["seg_sigma"] ** 2) / (ne + ks)
            base.append(abs(float(R[:, 0].mean()) - l["vrai"]))
        else:
            mu, var = l["seg_mu"], l["seg_sigma"] ** 2
            base.append(abs(l["seg_mu"] - l["vrai"]))
        s = max(var ** 0.5 * f, 0.01)
        err.append(abs(mu - l["vrai"]))
        dedans.append(abs(l["vrai"] - mu) <= taux.Z90 * s)
    return {"mae": float(np.mean(err)), "couverture": float(np.mean(dedans)), "mae_base": float(np.mean(base))}


def ajuster(annee: str = "2025", n: int = 300, graine: int = 0, ecrire: bool = True) -> dict:
    t0 = time.time()
    lignes = _lignes_taux(annee, n, graine)
    print(f"  {len(lignes)} offres ({time.time() - t0:.0f} s)", flush=True)
    grille = {}
    for g in (0.5, 1.0, 2.0, 3.0):
        for h in (45, 90, 120, 180, 365, 730):
            for b in (0.0, 1.0, 3.0, 5.0, 10.0, 20.0):
                for km in (0.5, 1.0, 3.0, 10.0):
                    grille[(g, h, b, km)] = _evaluer(lignes, g, h, b, km, 3.0, 1.0)["mae"]
    g, h, b, km = min(grille, key=grille.get)
    print(f"  moyenne : γ={g} demi-vie={h} bonus={b} k={km} → MAE {grille[(g, h, b, km)]:.4f}", flush=True)
    essais = {}
    for ks in (0.5, 1.0, 3.0, 10.0):
        for f10 in range(8, 21):
            essais[(ks, f10 / 10)] = _evaluer(lignes, g, h, b, km, ks, f10 / 10)
    ks, f = min(essais, key=lambda c: (abs(essais[c]["couverture"] - 0.8), c[1]))
    final = essais[(ks, f)]
    print(f"  dispersion : k={ks} facteur={f} → couverture {final['couverture']:.3f}", flush=True)
    sortie = {"taux": {"gamma": g, "demi_vie": h, "bonus_acheteur": b, "k_moyenne": km, "k_sigma": ks,
                       "facteur_sigma": f},
              "ajuste_sur": {"annee": annee, "marches": n, "offres": len(lignes), "mae": round(final["mae"], 5),
                             "mae_base_simple": round(final["mae_base"], 5),
                             "couverture_10_90": round(final["couverture"], 4),
                             "base_simple": "moyenne simple des taux passés de la société (segment si aucun)",
                             "appris_jusqu_au": f"{annee}-12-31", "duree_s": round(time.time() - t0)}}
    if ecrire:
        with open(taux.FICHIER, "w", encoding="utf-8") as fh:
            json.dump(sortie, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    return sortie


# --------------------------------------------------------------------------- calibration de la chance (2025)

def table_calibration(courbes: list[dict], pas: int = 10, points: int = 21) -> dict:
    """Table croissante chance simulée → chance réelle : régression isotone sur (courbe, victoire réelle) aux x
    de la grille (un sur `pas`), lue en `points` valeurs régulières de 0 à 1, strictement croissante."""
    from sklearn.isotonic import IsotonicRegression
    c = np.array([l["courbe"][j] for l in courbes for j in range(0, len(l["courbe"]), pas)])
    g = np.array([float(l["gagne_grille"][j]) for l in courbes for j in range(0, len(l["courbe"]), pas)])
    iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(c, g)
    xs = [k / (points - 1) for k in range(points)]
    ys = [float(v) for v in iso.predict(xs)]
    for k in range(1, len(ys)):
        ys[k] = max(ys[k], ys[k - 1] + 1e-4)
    return {"x": xs, "y": [round(min(v, 1.0), 5) for v in ys], "couples": int(len(c)), "marches": len(courbes)}


def perte_calibration(courbes: list[dict], table: dict, pas: int = 10) -> float:
    """Log-perte moyenne de la calibration `table` sur ces marchés (chance annoncée contre issue réelle)."""
    xs = simulateur.grille()
    js = list(range(0, len(xs), pas))
    xj = [xs[j] for j in js]
    total, n = 0.0, 0
    for l in courbes:
        cal = simulateur.calibrer([l["courbe_brute"][j] for j in js], table, l.get("nombre_prevu") or 0.0, xj,
                                  l.get("estimation"))
        for pj, j in zip(cal, js):
            y = float(l["gagne_grille"][j])
            pj = min(1 - 1e-6, max(1e-6, pj))
            total -= y * math.log(pj) + (1 - y) * math.log(1 - pj)
            n += 1
    return total / max(n, 1)


def choisir_tranches(courbes: list[dict], candidats=(1, 2, 3, 4, 5), blocs: int = 5, pas: int = 10) -> tuple:
    """Le nombre de tranches de nombre prévu de la calibration, choisi par VALIDATION CROISÉE sur 2025 seulement
    (`blocs` blocs : on apprend sur les autres, on mesure la log-perte sur le bloc gardé). Étape D2."""
    essais = []
    for k in candidats:
        pertes = []
        for b in range(blocs):
            appr = [l for i, l in enumerate(courbes) if i % blocs != b]
            garde = [l for i, l in enumerate(courbes) if i % blocs == b]
            if not appr or not garde:
                continue
            tab = calibration_logistique(appr, pas=pas, tranches=k)
            pertes.append(perte_calibration(garde, {x: tab[x] for x in CLES_CALIBRATION}, pas))
        if pertes:
            essais.append({"tranches": k, "perte": round(float(np.mean(pertes)), 6), "blocs": len(pertes)})
    meilleur = min(essais, key=lambda e: e["perte"])
    return meilleur["tranches"], essais


def calibration_logistique(courbes: list[dict], bornes=None, pas: int = 10, tranches: int | None = None) -> dict:
    """Chance réelle = logistique(a + b · logit(chance simulée) + g · (x − 1) + h · (x − 1)² + e · T + f · (x − 1) · T),
    apprise par tranche de nombre prévu (régression logistique sur les couples (courbe brute à x, victoire réelle
    à x), aux x de la grille, un sur `pas`). T = log₁₀(estimation / 1 M DH).

    Lisse, croissante en chance simulée (b > 0). g et h corrigent la forme de la courbe en prix ; e et f disent
    qu'un gros marché se gagne plus souvent que la simulation ne l'annonce, surtout à prix élevé (étape D2 : sur
    2026, à 1,02, le dernier décile d'estimation se gagnait 76 % du temps pour 54 % annoncés). Les six termes
    battent les trois de C2 en validation croisée sur 2025 : log-perte 0,4978 contre 0,5087."""
    from sklearn.linear_model import LogisticRegression
    eps = simulateur.EPS_CHANCE
    if bornes is None:                       # les quantiles du nombre prévu, arrondis au demi
        nt = TIERS_CALIBRATION if tranches is None else int(tranches)
        prevus = [l.get("nombre_prevu") or 0.0 for l in courbes]
        bornes = [round(2 * float(np.quantile(prevus, k / nt))) / 2 for k in range(1, nt)]
        bornes = sorted(set(bornes))
    lim = (0.0,) + tuple(bornes) + (1e9,)
    xs = simulateur.grille()
    a, b, gx, hx, ex, fx, detail = [], [], [], [], [], [], []
    for de, fin in zip(lim[:-1], lim[1:]):
        sous = [l for l in courbes if de <= (l.get("nombre_prevu") or 0.0) < fin]
        js = range(0, len(xs), pas)
        c = np.clip(np.array([l["courbe_brute"][j] for l in sous for j in js]), eps, 1 - eps)
        x = np.array([xs[j] - 1.0 for l in sous for j in js])
        T = np.array([simulateur.taille_marche(l.get("estimation")) for l in sous for _ in js])
        g = np.array([float(l["gagne_grille"][j]) for l in sous for j in js])
        Z = np.column_stack([np.log(c / (1 - c)), x, x * x, T, x * T])
        lr = LogisticRegression(C=1e6, max_iter=3000).fit(Z, g)
        co = [round(float(v), 5) for v in lr.coef_[0]]
        a.append(round(float(lr.intercept_[0]), 5))
        b.append(round(max(co[0], 0.05), 5))
        gx.append(co[1])
        hx.append(co[2])
        ex.append(co[3])
        fx.append(co[4])
        detail.append({"de": de, "a": None if fin >= 1e9 else fin, "marches": len(sous), "couples": int(len(c))})
    return {"bornes": list(bornes), "a": a, "b": b, "g": gx, "h": hx, "e": ex, "f": fx, "tranches": detail}


def calibrer(chemin_courbes: str, facteur: float, mesure_2025: dict | None = None, ecrire: bool = True,
             tranches: int | None = None) -> dict:
    """Appris sur les courbes de 2025 (sans calibration) : la calibration logistique et le meilleur taux fixe de
    chaque tranche de nombre d'offres (jamais sous le plancher), écrits dans la section « simulation ».
    Étape D2 : le nombre de tranches de la calibration est choisi par validation croisée sur ces mêmes courbes
    de 2025 (choisir_tranches), jamais sur 2026."""
    import pickle
    with open(chemin_courbes, "rb") as f:
        lu = pickle.load(f)
    courbes = lu["backtest"] if isinstance(lu, dict) else lu
    nt, essais_tranches = choisir_tranches(courbes) if tranches is None else (tranches, [])
    print(f"  tranches de calibration : {nt} (validation croisée sur 2025 : {essais_tranches})", flush=True)
    t = calibration_logistique(courbes, tranches=nt)
    fixes = meilleurs_fixes(courbes)
    with open(taux.FICHIER, encoding="utf-8") as f:
        tout = json.load(f)
    # Les réglages de la foule (étape D2, commande « foule ») sont gardés tels quels.
    garde = {k: v for k, v in (tout.get("simulation") or {}).items()
             if k in ("forme_echelle", "foule_dispersion", "foule_reglee")}
    tout["simulation"] = {"facteur_marche": facteur, "plancher": simulateur.PLANCHER, "alerte": simulateur.ALERTE,
                          **garde,
                          "calibration": {k: t[k] for k in CLES_CALIBRATION},
                          "fixes_2025": fixes,
                          "appris": {"annee": "2025", "marches": len(courbes), "tranches_calibration": t["tranches"],
                                     "appris_jusqu_au": "2025-12-31", "tranches_choisies": nt,
                                     "validation_croisee": essais_tranches, **(mesure_2025 or {})}}
    if ecrire:
        with open(taux.FICHIER, "w", encoding="utf-8") as f:
            json.dump(tout, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return tout["simulation"]


# --------------------------------------------------------------------------- ligne de commande

def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m copilote.mesures_simulation")
    p.add_argument("commande", choices=("ajuster", "foule", "mesurer", "rejeux", "tout", "calibrer"))
    p.add_argument("--sans-extremes", action="store_true",
                   help="etape E eteinte : mesure l'avant / apres des societes a offres extremes")
    p.add_argument("--n", type=int)
    p.add_argument("--annee")
    p.add_argument("--scenarios", type=int, default=simulateur.SCENARIOS)
    p.add_argument("--courbes", help="fichier pickle où garder les courbes (essais de règles de zone)")
    p.add_argument("--facteur", type=float, help="mesurer : facteur de l'effet de marché, sans calibration (essais)")
    p.add_argument("--graine", type=int)
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.commande == "ajuster":
        print(json.dumps(ajuster(a.annee or "2025", a.n or 300), ensure_ascii=False, indent=2))
        return 0
    if a.commande == "foule":
        r = regler_foule(a.n or 150, a.annee or "2025", a.graine if a.graine is not None else 13)
        config.RAPPORTS.mkdir(parents=True, exist_ok=True)
        (config.RAPPORTS / "copilote_etape_D2_foule.json").write_text(
            json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(r["choix"], ensure_ascii=False, indent=1))
        return 0
    if a.commande == "calibrer":
        print(json.dumps(calibrer(a.courbes, a.facteur if a.facteur is not None else
                                  taux.charger_simulation()["facteur_marche"]), ensure_ascii=False, indent=2))
        return 0
    sortie = {"reglages_taux": taux.charger_reglages(), "reglages_simulation": taux.charger_simulation()}
    # --facteur : les autres réglages de simulation.json sont gardés (échelle de la forme, dispersion de la foule),
    # seule la calibration est retirée — c'est ce qu'il faut pour apprendre la calibration sur 2025.
    rsim = None if a.facteur is None else {**taux.charger_simulation(), "facteur_marche": a.facteur,
                                           "calibration": None}
    if rsim:
        sortie["reglages_simulation"] = rsim
    if a.commande in ("mesurer", "tout"):
        a2025 = (a.annee or "2026") != "2026"
        graine = a.graine if a.graine is not None else (13 if a2025 else 1)
        sortie["backtest"] = mesurer(a.annee or "2026", a.n or 500, graine, scenarios=a.scenarios, rsim=rsim,
                                     hors_echantillon=a2025, extremes=not a.sans_extremes)
        if a.courbes:
            garder_courbes(a.courbes, backtest=sortie["backtest"]["_lignes"])
        print("backtest", json.dumps(sortie["backtest"]["resume"], ensure_ascii=False, default=str))
    if a.commande in ("rejeux", "tout"):
        sortie["rejeux"] = rejeux(scenarios=a.scenarios)
        print("rejeux", json.dumps(sortie["rejeux"]["resume"], ensure_ascii=False, default=str))
    if a.courbes:
        garder_courbes(a.courbes, **{k: v.pop("_lignes") for k, v in sortie.items() if isinstance(v, dict) and "_lignes" in v})
    for v in sortie.values():
        if isinstance(v, dict):
            v.pop("_lignes", None)
    config.RAPPORTS.mkdir(parents=True, exist_ok=True)
    essai = config.RAPPORTS / f"copilote_etape_C_essai_{a.annee or '2026'}_{a.facteur}.json"
    cible = SORTIE if (a.annee or "2026") == "2026" and rsim is None else essai
    with open(cible, "w", encoding="utf-8") as f:
        json.dump(sortie, f, ensure_ascii=False, indent=1, default=str)
    print(f"→ {cible}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
