"""Étape D : backtest de la décision (règle « GO + prix recommandé ») sur 2026.

    python -m copilote.mesures_decision courbes [--dossier D]   garde les courbes de chance et les vraies issues
                                                                 de 2026 (500 marchés) et de 2025 (300 marchés)
    python -m copilote.mesures_decision backtest [--dossier D]  seuils choisis sur 2025, mesure sur 2026
                                                                 → rapports/copilote_etape_D_mesures.json

Sans fuite : la chance de chaque marché vient du simulateur de C2 (historique d'avant le jour du marché) ; les seuils
« GO » et les taux fixes de comparaison sont choisis sur 2025 seulement ; 2026 ne sert qu'à mesurer. L'issue réelle de
notre offre fictive est rejouée parmi les vraies offres du PV avec la règle de construire_base (donnees.rejouer_attribution).

Coûts fictifs : 0,80, 0,85 et 0,90 × l'estimation, marge minimale 5 % du coût. Dans le backtest, la décision ne voit que
le gain espéré, la chance, la marge et la nature du marché (pas l'historique de l'acheteur ni les groupes).

Étape D2 : le gain espéré est NET des frais fixes de la soumission. Le backtest les fixe à 10 000 DH par dossier
(FRAIS_BACKTEST) et montre à part l'effet de 0, 10 000 et 30 000 DH sur le nombre d'AO en GO. La largeur de lissage du
gain (le prix recommandé est le maximum du gain net lissé) et les trois seuils GO (gain en part de l'estimation, gain en
dirhams, chance) sont choisis sur 2025.
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

import numpy as np

from . import config, decision, mesures_simulation as ms

COUTS = (0.80, 0.85, 0.90)            # coûts fictifs, en part de l'estimation
MARGE_MIN = 0.05
XS = [(1600 + j) / 2000 for j in range(801)]
FIXES = ms.FIXES
TIERS = (5.5, 10.5)                   # tiers de nombre prévu de concurrents (ceux de la calibration de C2)
SEUILS_GAIN = (0.005, 0.01, 0.015, 0.02, 0.03)
SEUILS_CHANCE = (0.05, 0.10, 0.15, 0.20, 0.30)
SEUILS_GAIN_DH = (0, 25_000, 50_000, 100_000, 200_000)     # étape D2 : le gain espéré minimum en dirhams
FRAIS_BACKTEST = 10_000.0                                  # frais fixes d'un dossier dans le backtest
FRAIS_ESSAIS = (0.0, 10_000.0, 30_000.0)                   # pour montrer l'effet des frais sur le nombre de GO
LISSAGES = (5, 10, 20, 40, 60, 80)                         # largeurs de lissage essayées (±0,0025 à ±0,04)
CHAMPS = ("courbe", "gagne_grille", "fixes", "tranche", "nb_offres", "nombre_prevu", "identifiant", "estimation",
          "attribue")


def courbes(dossier: Path, n_2026: int = 500, n_2025: int = 1000) -> None:
    """Rejoue le backtest de C2 en gardant, pour chaque marché attribué, la courbe de chance calibrée, l'issue réelle
    d'une offre fictive à chaque taux de la grille, et l'estimation (pour compter en dirhams).
    Étape D2 : 1 000 marchés de 2025 (la calibration et les seuils y sont appris), 500 de 2026 (la mesure)."""
    for annee, n, graine, hors in (("2026", n_2026, 1, False), ("2025", n_2025, 13, True)):
        r = ms.mesurer(annee, n, graine, hors_echantillon=hors)
        lignes = [{k: l.get(k) for k in CHAMPS} for l in r["_lignes"] if "courbe" in l]
        chemin = dossier / f"decision_courbes_{annee}.pkl"
        with open(chemin, "wb") as f:
            pickle.dump(lignes, f)
        print(f"{annee} : {len(lignes)} marchés attribués → {chemin}", flush=True)


# --------------------------------------------------------------------------- la règle et ses points de comparaison

def _tiers(prevu: float | None) -> int:
    return 0 if prevu is None or prevu < TIERS[0] else (1 if prevu < TIERS[1] else 2)


def _compte() -> dict:
    return {"joues": 0, "victoires": 0, "gain_dh": 0.0, "gain_points": 0.0, "frais_dh": 0.0}


def _ajouter(r: dict, gagne: bool, x: float, c: float, estimation: float, frais_dh: float = 0.0) -> None:
    r["joues"] += 1
    r["frais_dh"] += frais_dh                       # un dossier déposé coûte ses frais fixes, gagné ou perdu
    r["gain_dh"] -= frais_dh
    if gagne:
        r["victoires"] += 1
        r["gain_dh"] += (x - c) * estimation
        r["gain_points"] += x - c


def _fin(r: dict, total: int) -> dict:
    return {**r, "gain_dh": round(r["gain_dh"]), "frais_dh": round(r["frais_dh"]),
            "gain_points": round(r["gain_points"], 4),
            "taux_victoire": (r["victoires"] / r["joues"]) if r["joues"] else None,
            "gain_par_ao_joue_dh": round(r["gain_dh"] / r["joues"]) if r["joues"] else None, "marches": total}


def evaluations(lignes: list[dict], c: float, reg: dict, frais_dh: float = 0.0) -> list[tuple]:
    """Le prix recommandé et le gain espéré de chaque marché pour ce coût : ils ne dépendent pas des seuils GO, on
    ne les calcule donc qu'une fois (la recherche des seuils en essaie des dizaines)."""
    sortie = []
    for l in lignes:
        E = l["estimation"] or 1.0
        sortie.append((l, decision.evaluer(XS, l["courbe"], E, c * E, MARGE_MIN, reg, l["nombre_prevu"], frais_dh)))
    return sortie


def jouer_evaluations(evs: list[tuple], c: float, reg: dict, jouer=(decision.GO,)) -> dict:
    """La règle « décision + prix recommandé » : on joue au prix recommandé quand la décision fait partie de `jouer`.
    Le gain compté est le gain RÉEL (prix − coût si on gagne) moins les frais fixes de chaque dossier déposé."""
    r, petits, gros = _compte(), _compte(), _compte()
    decisions = {decision.GO: 0, decision.ETUDIER: 0, decision.NOGO: 0}
    for l, ev in evs:
        E = l["estimation"] or 1.0
        d = decision.decider(ev, None, {"prevu": l["nombre_prevu"]}, reg)["decision"]
        decisions[d] += 1
        if d in jouer and ev["reco"]:
            x = ev["reco"]["x"]
            g = bool(l["gagne_grille"][decision.indice_de(XS, x)])
            _ajouter(r, g, x, c, E, ev["frais_dh"])
            _ajouter(petits if (l["nombre_prevu"] or 0) < reg["petit_marche"] else gros, g, x, c, E, ev["frais_dh"])
    return {**_fin(r, len(evs)), "decisions": decisions, "petits_marches": _fin(petits, 0), "gros_marches": _fin(gros, 0)}


def jouer_regle(lignes: list[dict], c: float, reg: dict, jouer=(decision.GO,), frais_dh: float = 0.0) -> dict:
    return jouer_evaluations(evaluations(lignes, c, reg, frais_dh), c, reg, jouer)


def toujours(lignes: list[dict], x: float, c: float, frais_dh: float = 0.0) -> dict:
    r = _compte()
    j = decision.indice_de(XS, x)
    for l in lignes:
        _ajouter(r, bool(l["gagne_grille"][j]), x, c, l["estimation"] or 1.0, frais_dh)
    return _fin(r, len(lignes))


def _admis(c: float) -> list[int]:
    xmin = max(decision.charger_reglages()["plage"]["plancher"], c * (1 + MARGE_MIN))
    return [k for k, x in enumerate(FIXES) if x >= xmin - 1e-12]


def meilleur_fixe_2025(lignes_2025: list[dict], c: float) -> dict:
    """Le taux fixe (global, et par tiers de nombre prévu) qui maximise le gain total de 2025 pour ce coût, avec la même
    contrainte que la règle : jamais sous le plancher, jamais sous coût × (1 + marge minimale)."""
    adm = _admis(c)

    def meilleur(sous):
        if not sous or not adm:
            return None
        gains = np.zeros(len(adm))
        taux = np.array([FIXES[k] for k in adm])
        for l in sous:
            g = np.array([bool(l["fixes"][k]) for k in adm], dtype=float)
            gains += g * (taux - c) * (l["estimation"] or 1.0)
        return FIXES[adm[int(np.argmax(gains))]]           # les frais fixes, payés partout, ne changent pas le choix

    return {"global": meilleur(lignes_2025),
            "tiers": [meilleur([l for l in lignes_2025 if _tiers(l["nombre_prevu"]) == t]) for t in range(3)]}


LIBELLES_TRANCHES = ("petit marché (moins de 5,5 concurrents prévus)", "marché moyen (5,5 à 10,5 concurrents prévus)",
                     "gros marché (plus de 10,5 concurrents prévus)")
REGLE_SIMPLE = config.ICI / "copilote" / "regle_simple_2025.json"


def apprendre_regle_simple(lignes_2025: list[dict]) -> dict:
    """La « règle simple » affichée à l'étape ⑥ : pour chaque tranche de nombre prévu de concurrents (et pour tous), la part
    des estimations gagnées à chaque taux fixe de la grille, sur 2025. Le meilleur taux fixe d'un coût c est ensuite le
    maximum de (taux − c) × w(taux) sur les taux permis : c'est exactement le choix de `meilleur_fixe_2025`, pour n'importe
    quel coût (le fichier n'est donc pas lié aux trois coûts fictifs)."""
    def w(sous):
        total = sum((l["estimation"] or 1.0) for l in sous)
        return [round(sum((l["estimation"] or 1.0) * bool(l["fixes"][k]) for l in sous) / total, 6) if total else 0.0
                for k in range(len(FIXES))]

    tranches = []
    for t in range(3):
        sous = [l for l in lignes_2025 if _tiers(l["nombre_prevu"]) == t]
        tranches.append({"borne": TIERS[t] if t < 2 else None, "libelle": LIBELLES_TRANCHES[t], "marches": len(sous), "w": w(sous)})
    return {"_aide": "Règle simple apprise sur 2025 (python -m copilote.mesures_decision regle-simple). w[k] = part des estimations "
                     "gagnées en jouant le taux fixe taux[k] sur les marchés 2025 de la tranche. Meilleur taux fixe d'un coût c = "
                     "maximum de (taux − c) × w sur les taux entre max(plancher ; c × (1 + marge minimale)) et le plafond.",
            "appris_sur": "2025", "taux": FIXES, "tranches": tranches,
            "tout": {"libelle": "tous les marchés", "marches": len(lignes_2025), "w": w(lignes_2025)}}


def jouer_ligne_fixe(evs: list[tuple], c: float, reg: dict, frais_dh: float = 0.0) -> dict:
    """La ligne « règle simple apprise sur 2025 » du tableau de choix (copilote/regle_simple_2025.json), jouée telle
    quelle sur chaque marché : c'est exactement le prix que la page affiche sur cette ligne."""
    r = _compte()
    for l, ev in evs:
        pt = next((x for x in ev["tableau"] if x["cle"] == "fixe"), None)
        if pt is None:
            continue
        _ajouter(r, bool(l["gagne_grille"][pt["indice"]]), pt["x"], c, l["estimation"] or 1.0, frais_dh)
    return _fin(r, len(evs))


def regle_simple_2025(lignes_2025: list[dict], c: float) -> dict:
    """Le taux de la « règle simple apprise sur 2025 » pour ce coût, par tiers de nombre prévu : le maximum de
    (taux − c) × part des estimations gagnées, sur les marchés de 2025 de la tranche. C'est la ligne que la page
    affiche ; le backtest la joue telle quelle sur 2026."""
    adm = _admis(c)
    tiers = []
    for tr in range(3):
        sous = [l for l in lignes_2025 if _tiers(l["nombre_prevu"]) == tr]
        if not sous or not adm:
            tiers.append(None)
            continue
        total = sum((l["estimation"] or 1.0) for l in sous) or 1.0
        gains = [sum((l["estimation"] or 1.0) * bool(l["fixes"][k]) for l in sous) / total * (FIXES[k] - c)
                 for k in adm]
        tiers.append(FIXES[adm[int(np.argmax(gains))]])
    return {"tiers": tiers}


def jouer_fixe(lignes: list[dict], taux, c: float, frais_dh: float = 0.0) -> dict:
    """Un taux fixe pour tous (nombre) ou un taux par tiers de nombre prévu (liste de 3)."""
    r = _compte()
    for l in lignes:
        x = taux if not isinstance(taux, list) else taux[_tiers(l["nombre_prevu"])]
        if x is None:
            continue
        _ajouter(r, bool(l["fixes"][FIXES.index(x)]), x, c, l["estimation"] or 1.0, frais_dh)
    return _fin(r, len(lignes))


def avec_seuils(reg: dict, gain_go: float, chance_go: float, gain_go_dh: float = 0) -> dict:
    return {**reg, "gain": {**reg["gain"], "go": gain_go, "go_dh": gain_go_dh},
            "chance": {**reg["chance"], "go": chance_go}}


def choisir_lissage(lignes_2025: list[dict], frais_dh: float = FRAIS_BACKTEST) -> tuple[int, list]:
    """La largeur de lissage du gain espéré (le prix recommandé est le maximum du gain net lissé), choisie sur 2025 :
    celle qui rapporte le plus en jouant le prix recommandé sur TOUS les marchés — le choix du prix est ainsi séparé
    du choix des seuils GO. À égalité, la plus large (le prix est alors le plus stable)."""
    reg0 = decision.charger_reglages()
    essais = []
    for k in LISSAGES:
        reg = {**reg0, "lissage": k}
        total = sum(jouer_evaluations(evaluations(lignes_2025, c, reg, frais_dh), c, reg,
                                      jouer=(decision.GO, decision.ETUDIER, decision.NOGO))["gain_dh"]
                    for c in COUTS)
        essais.append({"lissage": k, "gain_total_dh": total})
    meilleur = max(essais, key=lambda e: (e["gain_total_dh"], e["lissage"]))
    return meilleur["lissage"], essais


def choisir_seuils(lignes_2025: list[dict], reg0: dict | None = None,
                   frais_dh: float = FRAIS_BACKTEST) -> tuple[dict, list]:
    """Les trois seuils « GO » (gain en part de l'estimation, gain en dirhams, chance) choisis sur 2025 : le triplet
    qui maximise le gain total (DH) des trois coûts fictifs ; à égalité, le plus exigeant."""
    reg0 = reg0 or decision.charger_reglages()
    evs = {c: evaluations(lignes_2025, c, reg0, frais_dh) for c in COUTS}
    essais = []
    for g in SEUILS_GAIN:
        for gdh in SEUILS_GAIN_DH:
            for ch in SEUILS_CHANCE:
                reg = avec_seuils(reg0, g, ch, gdh)
                total = sum(jouer_evaluations(evs[c], c, reg)["gain_dh"] for c in COUTS)
                essais.append({"gain_go": g, "gain_go_dh": gdh, "chance_go": ch, "gain_total_dh": total})
    meilleur = max(essais, key=lambda e: (e["gain_total_dh"], e["gain_go"], e["gain_go_dh"], e["chance_go"]))
    return meilleur, essais


def backtest(dossier: Path, seuils: dict | None = None) -> dict:
    with open(dossier / "decision_courbes_2026.pkl", "rb") as f:
        l26 = pickle.load(f)
    with open(dossier / "decision_courbes_2025.pkl", "rb") as f:
        l25 = pickle.load(f)
    reg0 = decision.charger_reglages()
    lissage, essais_lissage = choisir_lissage(l25)
    reg0 = {**reg0, "lissage": lissage}
    choix, essais = choisir_seuils(l25, reg0) if seuils is None else (seuils, [])
    reg = avec_seuils(reg0, choix["gain_go"], choix["chance_go"], choix.get("gain_go_dh") or 0)
    fixes_c2 = ms.taux.charger_simulation().get("fixes_2025", {})
    sortie = {"marches_2026": len(l26), "marches_2025": len(l25), "marge_min": MARGE_MIN,
              "frais_dh": FRAIS_BACKTEST, "lissage_choisi_sur_2025": lissage, "essais_lissage_2025": essais_lissage,
              "seuils_choisis_sur_2025": choix, "essais_2025": essais, "couts": {}}
    ok_095, ok_simple = 0, 0
    for c in COUTS:
        fixe = meilleur_fixe_2025(l25, c)
        simple = regle_simple_2025(l25, c)
        evs = evaluations(l26, c, reg, FRAIS_BACKTEST)
        regle = jouer_evaluations(evs, c, reg)
        etude = jouer_evaluations(evs, c, reg, jouer=(decision.GO, decision.ETUDIER))
        a95 = toujours(l26, 0.95, c, FRAIS_BACKTEST)
        fg = jouer_fixe(l26, fixe["global"], c, FRAIS_BACKTEST)
        ft = jouer_fixe(l26, fixe["tiers"], c, FRAIS_BACKTEST)
        fs = jouer_fixe(l26, simple["tiers"], c, FRAIS_BACKTEST)
        c2 = fixes_c2.get("tout", {}).get("taux")
        fc2 = jouer_fixe(l26, c2, c, FRAIS_BACKTEST) if c2 in FIXES else None
        b95 = regle["gain_dh"] >= a95["gain_dh"]
        bsimple = regle["gain_dh"] >= fs["gain_dh"]
        ok_095 += b95
        ok_simple += bsimple
        sortie["couts"][f"{c:.2f}"] = {
            "regle_go": regle, "regle_go_ou_a_etudier": etude, "toujours_0_95": a95,
            "regle_simple_2025": {"taux": simple["tiers"], **fs},
            "ligne_regle_simple_affichee": jouer_ligne_fixe(evs, c, reg, FRAIS_BACKTEST),
            "taux_fixe_2025_global": {"taux": fixe["global"], **fg},
            "taux_fixe_2025_par_tiers": {"taux": fixe["tiers"], **ft},
            "taux_fixe_c2_meilleure_victoire": None if fc2 is None else {"taux": c2, **fc2},
            "bat_toujours_0_95": bool(b95), "au_moins_aussi_bonne_que_la_regle_simple": bool(bsimple),
            "regle_au_moins_aussi_bonne_que_les_trois":
                bool(regle["gain_dh"] >= max(a95["gain_dh"], fg["gain_dh"], ft["gain_dh"]))}
    # L'effet des frais fixes sur le nombre d'AO en GO (le gain espéré d'un petit marché ne les couvre pas).
    sortie["effet_des_frais"] = []
    for f in FRAIS_ESSAIS:
        ligne = {"frais_dh": f}
        for c in COUTS:
            r = jouer_evaluations(evaluations(l26, c, reg, f), c, reg)
            ligne[f"{c:.2f}"] = {"go": r["decisions"][decision.GO], "a_etudier": r["decisions"][decision.ETUDIER],
                                 "no_go": r["decisions"][decision.NOGO], "gain_dh": r["gain_dh"]}
        sortie["effet_des_frais"].append(ligne)
    sortie["feu_vert"] = {"bat_0_95": ok_095, "bat_regle_simple": ok_simple, "sur": len(COUTS),
                          "ok": ok_095 == len(COUTS) and ok_simple >= 2}
    return sortie


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m copilote.mesures_decision")
    p.add_argument("commande", choices=("courbes", "backtest", "regle-simple"))
    p.add_argument("--dossier", default=str(config.ICI / "rapports"))
    p.add_argument("--n-2026", type=int, default=500)
    p.add_argument("--n-2025", type=int, default=1000)
    p.add_argument("--gain-go", type=float)
    p.add_argument("--chance-go", type=float)
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    dossier = Path(a.dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    if a.commande == "courbes":
        courbes(dossier, a.n_2026, a.n_2025)
        return 0
    if a.commande == "regle-simple":
        with open(dossier / "decision_courbes_2025.pkl", "rb") as f:
            r = apprendre_regle_simple(pickle.load(f))
        REGLE_SIMPLE.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print("→", REGLE_SIMPLE, [t["marches"] for t in r["tranches"]])
        return 0
    seuils = {"gain_go": a.gain_go, "chance_go": a.chance_go} if a.gain_go is not None and a.chance_go is not None else None
    r = backtest(dossier, seuils)
    # Étape D2 : le backtest a son propre fichier, celui de D (rapports/copilote_etape_D_mesures.json) n'est pas
    # réécrit — le rapport de D le cite.
    sortie = config.RAPPORTS / "copilote_etape_D2_mesures.json"
    sortie.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in r.items() if k != "essais_2025"}, ensure_ascii=False, indent=1))
    print("→", sortie)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
