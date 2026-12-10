"""Étape E : les sociétés qui déposent des offres extrêmes, et la prévision de leur comportement.

    python -m copilote.mesures_accompagnement decrire        le phénomène, en chiffres
    python -m copilote.mesures_accompagnement stabilite      une année prédit-elle la suivante ?
    python -m copilote.mesures_accompagnement fenetre        quelle longueur d'historique garder

Vocabulaire neutre (règle juridique du projet) : on parle d'« offre extrême » et de « société à offres
extrêmes ». Ce sont des faits statistiques de niveau d'offre, pas des accusations.

Une offre est dite :
  HAUTE  si son taux dépasse `haut` (1,10 par défaut) — elle tire le prix de référence vers le haut ;
  BASSE  si son taux est sous `bas` (0,90) — elle le tire vers le bas, sans descendre sous le plancher
         légal de 0,80 (décret 2-22-431 : au-delà de −20 % l'offre est écartée d'office).
Ces offres ne cherchent pas à gagner : une offre à 1,19 ne gagne jamais quand les autres sont à 1,01.
Mais elles décident du prix de référence, donc de qui gagne.
"""
from __future__ import annotations

import argparse
import statistics
from collections import defaultdict

from . import bases, probables

HAUT = 1.10
BAS = 0.90
PLANCHER = 0.80


def offres_par_societe(mem, debut: str | None = None, fin: str | None = None):
    """{société: [(date, taux)]} sur la fenêtre [debut, fin]."""
    out = defaultdict(list)
    for u in mem.unites:
        if debut is not None and u.date < debut:
            continue
        if fin is not None and u.date > fin:
            continue
        vus = set()
        for c in u.concurrents:
            k, t = c["cle"], c.get("taux")
            if k and k not in vus and t and 0.4 <= float(t) <= 1.6:
                vus.add(k)
                out[k].append((u.date, float(t)))
    return out


def parts(offres, haut=HAUT, bas=BAS):
    """part d'offres hautes, part d'offres basses, niveau médian de chacune."""
    t = [x for _, x in offres]
    h = [x for x in t if x > haut]
    b = [x for x in t if x < bas]
    return {
        "n": len(t),
        "p_haut": len(h) / len(t) if t else 0.0,
        "p_bas": len(b) / len(t) if t else 0.0,
        "niveau_haut": statistics.median(h) if h else None,
        "niveau_bas": statistics.median(b) if b else None,
        "n_haut": len(h), "n_bas": len(b),
    }


def decrire(mem):
    tout = offres_par_societe(mem)
    toutes = [x for v in tout.values() for _, x in v]
    n = len(toutes)
    h = [x for x in toutes if x > HAUT]
    b = [x for x in toutes if x < BAS]
    print(f"{n} offres de {len(tout)} sociétés, de {mem.dates[0]} à {mem.dates[-1]}\n")
    print(f"offres HAUTES (> {HAUT}) : {len(h)} = {100*len(h)/n:.2f} %   "
          f"médiane {statistics.median(h):.4f}" if h else "aucune haute")
    print(f"offres BASSES (< {BAS})  : {len(b)} = {100*len(b)/n:.2f} %   "
          f"médiane {statistics.median(b):.4f}" if b else "aucune basse")
    print("\n--- où se posent précisément les offres hautes")
    tranches = [(1.10, 1.15), (1.15, 1.18), (1.18, 1.1949), (1.1949, 1.1951), (1.1951, 1.20), (1.20, 1.6)]
    for a, z in tranches:
        k = [x for x in h if a <= x < z]
        print(f"   {a:.4f} à {z:.4f} : {len(k):5d} offres = {100*len(k)/len(h):5.1f} % des hautes")
    print("\n--- où se posent précisément les offres basses")
    for a, z in [(0.4, 0.80), (0.80, 0.8051), (0.8051, 0.82), (0.82, 0.85), (0.85, 0.90)]:
        k = [x for x in b if a <= x < z]
        print(f"   {a:.4f} à {z:.4f} : {len(k):5d} offres = {100*len(k)/len(b):5.1f} % des basses")

    print("\n--- les sociétés les plus concernées (au moins 10 offres)")
    lignes = []
    for cle, v in tout.items():
        p = parts(v)
        if p["n"] >= 10 and (p["p_haut"] + p["p_bas"]) > 0:
            lignes.append((cle, p))
    lignes.sort(key=lambda x: -(x[1]["p_haut"] + x[1]["p_bas"]))
    print(f"{len(lignes)} sociétés avec au moins 10 offres et au moins une offre extrême")
    print(f"{'société':34s} {'offres':>6s} {'hautes':>7s} {'basses':>7s} {'niv.haut':>9s} {'niv.bas':>8s}")
    for cle, p in lignes[:25]:
        print(f"{cle[:34]:34s} {p['n']:6d} {100*p['p_haut']:6.1f}% {100*p['p_bas']:6.1f}% "
              f"{(p['niveau_haut'] or 0):9.4f} {(p['niveau_bas'] or 0):8.4f}")

    # combien de marchés contiennent au moins une offre extrême ?
    avec_h = avec_b = tot = 0
    for u in mem.unites:
        t = [float(c["taux"]) for c in u.concurrents if c.get("taux") and 0.4 <= float(c["taux"]) <= 1.6]
        if not t:
            continue
        tot += 1
        avec_h += any(x > HAUT for x in t)
        avec_b += any(x < BAS for x in t)
    print(f"\nmarchés avec au moins une offre haute : {avec_h} / {tot} = {100*avec_h/tot:.1f} %")
    print(f"marchés avec au moins une offre basse  : {avec_b} / {tot} = {100*avec_b/tot:.1f} %")


def stabilite(mem, min_offres: int = 5):
    """Le comportement d'une année se reproduit-il l'année suivante ?
    On apprend sur les 12 mois qui précèdent le 1er octobre 2025 et on vérifie sur les 12 suivants."""
    a = offres_par_societe(mem, "20241003", "20250930")
    b = offres_par_societe(mem, "20251001", "20261001")
    communes = [k for k in a if k in b and len(a[k]) >= min_offres and len(b[k]) >= min_offres]
    print(f"{len(communes)} sociétés présentes dans les deux périodes avec au moins {min_offres} offres\n")

    classes = [(0.0, 0.001, "jamais d'offre extrême"), (0.001, 0.15, "moins de 15 %"),
               (0.15, 0.35, "15 à 35 %"), (0.35, 0.65, "35 à 65 %"), (0.65, 1.01, "plus de 65 %")]
    print(f"{'comportement en periode 1':28s} {'societes':>9s} {'part extreme moyenne':>21s} {'en periode 2':>13s}")
    for lo, hi, nom in classes:
        g = [k for k in communes if lo <= (parts(a[k])["p_haut"] + parts(a[k])["p_bas"]) < hi]
        if not g:
            continue
        p1 = statistics.mean(parts(a[k])["p_haut"] + parts(a[k])["p_bas"] for k in g)
        p2 = statistics.mean(parts(b[k])["p_haut"] + parts(b[k])["p_bas"] for k in g)
        print(f"{nom:28s} {len(g):9d} {100*p1:20.1f}% {100*p2:12.1f}%")

    # corrélation et pouvoir de classement
    x = [parts(a[k])["p_haut"] + parts(a[k])["p_bas"] for k in communes]
    y = [parts(b[k])["p_haut"] + parts(b[k])["p_bas"] for k in communes]
    if len(x) > 2 and statistics.pstdev(x) and statistics.pstdev(y):
        mx, my = statistics.mean(x), statistics.mean(y)
        cov = sum((u - mx) * (v - my) for u, v in zip(x, y)) / len(x)
        r = cov / (statistics.pstdev(x) * statistics.pstdev(y))
        print(f"\ncorrélation entre les deux périodes : {r:.3f}")
    # AUC : une société extrême en période 1 l'est-elle en période 2 ?
    vrai = [1 if v > 0.15 else 0 for v in y]
    paires = concordantes = 0
    for i in range(len(x)):
        for j in range(len(x)):
            if vrai[i] == 1 and vrai[j] == 0:
                paires += 1
                concordantes += (x[i] > x[j]) + 0.5 * (x[i] == x[j])
    if paires:
        print(f"AUC (prévoir « plus de 15 % d'offres extrêmes ») : {concordantes/paires:.3f}  "
              f"({sum(vrai)} sociétés concernées sur {len(vrai)})")


def fenetre(mem, min_offres: int = 5):
    """Quelle longueur d'historique prédit le mieux la période suivante ?"""
    print("prévision de la part d'offres extrêmes sur les 12 mois à partir du 01/10/2025\n")
    b = offres_par_societe(mem, "20251001", "20261001")
    print(f"{'fenetre apprise':22s} {'societes':>9s} {'erreur abs. moyenne':>20s} {'AUC':>7s}")
    for nom, debut in (("6 mois", "20250401"), ("12 mois", "20241001"), ("18 mois", "20240401"),
                       ("tout l'historique", None)):
        a = offres_par_societe(mem, debut, "20250930")
        communes = [k for k in a if k in b and len(a[k]) >= min_offres and len(b[k]) >= min_offres]
        if not communes:
            continue
        x = [parts(a[k])["p_haut"] + parts(a[k])["p_bas"] for k in communes]
        y = [parts(b[k])["p_haut"] + parts(b[k])["p_bas"] for k in communes]
        err = statistics.mean(abs(u - v) for u, v in zip(x, y))
        vrai = [1 if v > 0.15 else 0 for v in y]
        paires = conc = 0
        for i in range(len(x)):
            for j in range(len(x)):
                if vrai[i] == 1 and vrai[j] == 0:
                    paires += 1
                    conc += (x[i] > x[j]) + 0.5 * (x[i] == x[j])
        auc = conc / paires if paires else float("nan")
        print(f"{nom:22s} {len(communes):9d} {err:19.4f} {auc:7.3f}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("quoi", choices=["decrire", "stabilite", "fenetre"])
    p.add_argument("--min-offres", type=int, default=5)
    a = p.parse_args()
    mem = probables.memoire(bases.historique, bases.chemin_historique())
    if a.quoi == "decrire":
        decrire(mem)
    elif a.quoi == "stabilite":
        stabilite(mem, a.min_offres)
    else:
        fenetre(mem, a.min_offres)


if __name__ == "__main__":
    main()
