"""Étape E : les sociétés à offres extrêmes, et la prévision de leur niveau sur un AO.

Fait mesuré (python -m copilote.mesures_accompagnement decrire, 135 627 offres) :
  - 14,45 % des offres sont HAUTES (taux > 1,10), de niveau médian 1,1772 ;
  - 2,62 % sont BASSES (taux < 0,90), de niveau médian 0,8050, et 44 % d'entre elles se posent
    entre 0,8000 et 0,8051, juste au-dessus du seuil légal d'exclusion de −20 % ;
  - 57,9 % des marchés contiennent au moins une offre haute.
Une offre à 1,19 ne gagne jamais quand les autres sont à 1,01 : elle ne cherche pas à gagner, elle
déplace le prix de référence P = (moyenne + estimation) / 2. C'est elle qui décide de qui gagne.

Fait mesuré (… stabilite) : ce comportement se reproduit. Entre les 12 mois avant le 01/10/2025 et
les 12 suivants, la corrélation de la part d'offres extrêmes d'une société est de 0,560 et l'AUC de
« cette société fera plus de 15 % d'offres extrêmes » est de 0,759. Une société à plus de 65 % en
période 1 est à 51,4 % en période 2 ; une société à 0 % reste à 8,2 %.

Fait mesuré (… fenetre) : 12 mois d'historique prédisent aussi bien que tout l'historique
(erreur 0,1267, AUC 0,759) et mieux que 6 mois (0,1285, AUC 0,752, et 700 sociétés de moins
documentées). On garde donc **12 mois**.

Vocabulaire neutre, règle juridique du projet : « offre extrême », « société à offres extrêmes ».
Ce sont des faits statistiques de niveau d'offre, jamais des accusations. Le copilote ne propose
rien à personne : il prévoit ce que les autres vont déposer, pour en déduire le prix de référence.
"""
from __future__ import annotations

import math
import statistics
from datetime import date, timedelta

REGLAGES = {
    "haut": 1.10,            # au-dessus : offre haute
    "bas": 0.90,             # en dessous : offre basse
    "plancher": 0.80,        # décret 2-22-431 : sous 0,80 l'offre est écartée d'office
    "fenetre_jours": 365,    # 12 mois (mesuré : aussi bon que tout, mieux que 6 mois)
    "k": 3.0,                # rapprochement d'une société vers le niveau de référence, en offres
    "k_reference": 300.0,    # rapprochement des marchés similaires vers toute la fenêtre, en offres
    "min_offres": 3,         # en dessous, la société n'a pas d'avis propre : celui du segment
    "sigma_min": 0.006,      # dispersion minimale d'une offre extrême
    "sigma_defaut": 0.012,
    "p_haut_defaut": 0.1445,  # la base entière, à défaut de segment
    "p_bas_defaut": 0.0262,
    "niveau_haut_defaut": 1.1772,
    "niveau_bas_defaut": 0.8050,
    "taux_min": 0.4, "taux_max": 1.6,
}


def _borne_fenetre(limite: str | None, jours: int) -> str:
    """La date, en AAAAMMJJ, à partir de laquelle on regarde. `limite` est la coupure (incluse)."""
    if limite is None:
        return "00000000"
    try:
        d = date(int(limite[:4]), int(limite[4:6]), int(limite[6:8]))
    except (ValueError, IndexError):
        return "00000000"
    return (d - timedelta(days=jours)).strftime("%Y%m%d")


def offres_fenetre(mem, n: int, depuis: str) -> dict[str, list[float]]:
    """{société: [taux]} sur les unités visibles (indices < n) datées d'au moins `depuis`.

    Gardé dans la mémoire, par couple (n, depuis) : une analyse en appelle une seule version."""
    cle = ("_extremes", n, depuis)
    cache = getattr(mem, "_cache_extremes", None)
    if cache is None:
        cache = mem._cache_extremes = {}
    if cle in cache:
        return cache[cle]
    r = REGLAGES
    out: dict[str, list[float]] = {}
    for i in range(min(n, len(mem.unites))):
        u = mem.unites[i]
        if u.date < depuis:
            continue
        vus = set()
        for c in u.concurrents:
            k, t = c["cle"], c.get("taux")
            if k and k not in vus and t:
                t = float(t)
                if r["taux_min"] <= t <= r["taux_max"]:
                    vus.add(k)
                    out.setdefault(k, []).append(t)
    cache[cle] = out
    return out


def _mesure(taux: list[float], r: dict) -> dict:
    haut = [t for t in taux if t > r["haut"]]
    bas = [t for t in taux if t < r["bas"]]
    return {"n": len(taux), "n_haut": len(haut), "n_bas": len(bas),
            "p_haut": len(haut) / len(taux) if taux else 0.0,
            "p_bas": len(bas) / len(taux) if taux else 0.0,
            "niveau_haut": statistics.median(haut) if haut else None,
            "niveau_bas": statistics.median(bas) if bas else None,
            "sigma_haut": statistics.pstdev(haut) if len(haut) > 1 else None,
            "sigma_bas": statistics.pstdev(bas) if len(bas) > 1 else None}


def reference(mem, n: int, depuis: str, unites_similaires: list | None = None,
              r: dict | None = None) -> dict:
    """Le niveau de référence : la part et le niveau des offres extrêmes attendus sur CET AO.

    Mesuré sur les marchés SIMILAIRES de la fenêtre, rapproché du niveau de tous les marchés de la
    fenêtre selon le nombre d'offres observées (poids n / (n + k_reference)). Les similaires parlent
    beaucoup plus juste — 6 à 10 % d'offres hautes contre 14,4 % sur toute la base — mais ils sont
    parfois peu nombreux : un seuil brutal ferait sauter la prévision d'un AO à l'autre.

    C'est aussi ce que déposent les sociétés non identifiées du simulateur."""
    r = r or REGLAGES
    taux: list[float] = []
    if unites_similaires:
        vu = set()
        for u in unites_similaires:
            if u.date < depuis or id(u) in vu:
                continue
            vu.add(id(u))
            for c in u.concurrents:
                t = c.get("taux")
                if t and r["taux_min"] <= float(t) <= r["taux_max"]:
                    taux.append(float(t))
    sim = _mesure(taux, r)
    glob = _mesure([t for v in offres_fenetre(mem, n, depuis).values() for t in v], r)
    if glob["n"] < 200:                      # base trop pauvre : les valeurs mesurées sur toute la base
        return {**{k: r[f"{k}_defaut"] for k in ("p_haut", "p_bas", "niveau_haut", "niveau_bas")},
                "n": glob["n"], "n_similaires": sim["n"], "poids_similaires": 0.0,
                "origine": "valeurs de la base entière"}
    kr = float(r["k_reference"])
    w = sim["n"] / (sim["n"] + kr) if sim["n"] else 0.0

    def _mel(cle: str, defaut: float) -> float:
        a, b = sim[cle], glob[cle]
        if a is None:
            return b if b is not None else defaut
        if b is None:
            return a
        return w * a + (1 - w) * b

    return {"n": glob["n"], "n_similaires": sim["n"], "poids_similaires": round(w, 3),
            "origine": ("marchés similaires" if w >= 0.5 else "marchés similaires et toute la fenêtre"),
            "p_haut": _mel("p_haut", r["p_haut_defaut"]), "p_bas": _mel("p_bas", r["p_bas_defaut"]),
            "niveau_haut": _mel("niveau_haut", r["niveau_haut_defaut"]),
            "niveau_bas": _mel("niveau_bas", r["niveau_bas_defaut"])}


def profil(mem, n: int, cle: str, ref: dict, depuis: str, r: dict | None = None) -> dict:
    """La prévision pour une société : avec quelle probabilité elle dépose une offre haute, une offre
    basse, et à quel niveau. Rapproché de `ref` quand la société a peu d'offres (poids n / (n + k))."""
    r = r or REGLAGES
    taux = offres_fenetre(mem, n, depuis).get(cle, [])
    m = _mesure(taux, r)
    k = r["k"]
    w = m["n"] / (m["n"] + k) if m["n"] else 0.0
    p_haut = w * m["p_haut"] + (1 - w) * ref["p_haut"]
    p_bas = w * m["p_bas"] + (1 - w) * ref["p_bas"]
    niveau_haut = m["niveau_haut"] if m["n_haut"] >= 2 else (
        (m["niveau_haut"] + ref["niveau_haut"]) / 2 if m["n_haut"] == 1 else ref["niveau_haut"])
    niveau_bas = m["niveau_bas"] if m["n_bas"] >= 2 else (
        (m["niveau_bas"] + ref["niveau_bas"]) / 2 if m["n_bas"] == 1 else ref["niveau_bas"])
    sigma = max(r["sigma_min"], m["sigma_haut"] or m["sigma_bas"] or r["sigma_defaut"])
    return {
        "p_haut": round(min(max(p_haut, 0.0), 1.0), 5),
        "p_bas": round(min(max(p_bas, 0.0), 1.0 - min(p_haut, 1.0)), 5),
        "niveau_haut": round(max(r["haut"], min(niveau_haut, r["taux_max"])), 5),
        "niveau_bas": round(max(r["plancher"], min(niveau_bas, r["bas"])), 5),
        "sigma": round(sigma, 5),
        "n": m["n"], "n_haut": m["n_haut"], "n_bas": m["n_bas"],
        "p_haut_brut": round(m["p_haut"], 5), "p_bas_brut": round(m["p_bas"], 5),
        "poids_propre": round(w, 3),
        "assez": m["n"] >= r["min_offres"],
    }


def etiquette(p: dict, r: dict | None = None) -> str:
    """Comment la page nomme ce comportement. Vocabulaire neutre, jamais d'accusation."""
    r = r or REGLAGES
    if not p["assez"]:
        return "peu d'offres récentes"
    t = p["p_haut_brut"] + p["p_bas_brut"]
    if t >= 0.65:
        return "offres extrêmes presque toujours"
    if t >= 0.35:
        return "offres extrêmes une fois sur deux"
    if t >= 0.15:
        return "offres extrêmes régulières"
    if t > 0:
        return "offres extrêmes occasionnelles"
    return "jamais d'offre extrême"


def calculer(mem, ctx, candidats: list[dict], limite: str | None,
             unites_similaires: list | None = None, r: dict | None = None) -> dict:
    """Le bloc « offres extrêmes » du dossier d'analyse : le niveau de référence, le profil de chaque
    candidate, et le nombre d'offres extrêmes attendu sur cet AO.

    Sans fuite : rien d'après `limite` n'est lu (offres_fenetre ne regarde que les indices < ctx.n)."""
    r = r or REGLAGES
    depuis = _borne_fenetre(limite, int(r["fenetre_jours"]))
    ref = reference(mem, ctx.n, depuis, unites_similaires, r)
    profils = {}
    att_h = att_b = 0.0
    for c in candidats:
        p = profil(mem, ctx.n, c["cle"], ref, depuis, r)
        p["etiquette"] = etiquette(p, r)
        profils[c["cle"]] = p
        pv = float(c.get("p") or 0.0)
        att_h += pv * p["p_haut"]
        att_b += pv * p["p_bas"]
    return {
        "reglages": {k: r[k] for k in ("haut", "bas", "plancher", "fenetre_jours", "k", "min_offres")},
        "depuis": depuis,
        "reference": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in ref.items()},
        "societes": profils,
        "attendu": {"hautes": round(att_h, 3), "basses": round(att_b, 3),
                    "total": round(att_h + att_b, 3)},
        "aide": ("Une offre haute (plus de %.0f %% de l'estimation) ou basse (moins de %.0f %%) ne cherche "
                 "pas à gagner, mais elle déplace le prix de référence. La part de chaque société est "
                 "mesurée sur ses %d derniers mois, rapprochée du niveau des marchés similaires quand "
                 "elle a peu d'offres." % (100 * r["haut"], 100 * r["bas"], r["fenetre_jours"] // 30)),
    }


def effet_sur_reference(taux_normaux: list[float], nb_hautes: float, nb_basses: float,
                        niveau_haut: float, niveau_bas: float) -> dict:
    """À titre d'explication sur la page : de combien les offres extrêmes déplacent le prix de référence.

    P = (moyenne des offres + 1) / 2 en taux. On compare P sans elles et P avec elles."""
    if not taux_normaux:
        return {}
    n = len(taux_normaux)
    s = sum(taux_normaux)
    p_sans = (s / n + 1.0) / 2.0
    nh, nb = max(nb_hautes, 0.0), max(nb_basses, 0.0)
    total = n + nh + nb
    p_avec = ((s + nh * niveau_haut + nb * niveau_bas) / total + 1.0) / 2.0 if total else p_sans
    return {"p_sans_extremes": round(p_sans, 5), "p_avec_extremes": round(p_avec, 5),
            "deplacement_points": round(100 * (p_avec - p_sans), 3),
            "offres_normales": n, "hautes": round(nh, 2), "basses": round(nb, 2)}
