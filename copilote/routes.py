"""Routes du copilote, branchées sur serveur.py par UNE inclusion :

    app.include_router(creer_routeur(SECRET, BASE, AO_BASE))

Trois niveaux d'accès, un routeur chacun :

    public    /copilote/entrer                       cookie visiteur seulement pour s'y présenter
    visiteur  la page des groupes et ses API         cookie visiteur seulement (nom saisi à l'entrée)
    protege   tout le reste du copilote              cookie visiteur ET code COPILOTE_ACCES si
                                                     COPILOTE_CODE_EXIGE=1 ; sinon cookie visiteur seul

La dépendance de chaque routeur s'applique d'office : une route ajoutée plus tard ne peut pas
oublier l'authentification. Les routes de `visiteur` sont comptées dans les limites de requêtes
du serveur et journalisées avec l'adresse IP ; tests/test_acces.py fige la liste de ces routes.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
from collections import OrderedDict
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, Response
from fastapi import Path as ParamChemin
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import (acces, acheteurs, analyse, api_groupes, api_similaires, autour_societe, bases, config,
               decision_donnees, entreprise, fiche_societe, probables, rejeu, similarite, soumissions, suivi,
               suivi_page, verite_rejeu)
from . import fusions as _fusions
from . import groupes as groupes_mod

STATIQUE = Path(__file__).resolve().parent.parent / "statique"
SANS_CACHE = {"Cache-Control": "no-store"}
NOINDEX = {"X-Robots-Tag": "noindex, nofollow"}
MAX_DONNEES_EN_MEMOIRE = 48         # sociétés gardées compressées (160 Ko bruts pour la plus grosse)


class AvisEntree(BaseModel):
    """Un avis sur une paire (cle_a + cle_b) ou sur tout un groupe (groupe). L'auteur n'en fait pas
    partie : il vient toujours de la session."""
    reponse: Literal["oui", "non", "nsp"]
    commentaire: str = Field("", max_length=api_groupes.MAX_COMMENTAIRE)
    groupe: int | None = None
    cle_a: str | None = Field(None, max_length=200)
    cle_b: str | None = Field(None, max_length=200)
    ajout: bool = False             # « Ajouter une société liée » : oui + commentaire obligatoires


class CorrespondanceEntree(BaseModel):
    """Validation, refus ou saisie à la main d'une correspondance entre l'acheteur d'un AO et l'historique.
    L'auteur n'en fait pas partie : il vient de la session."""
    cle_ao: str = Field(..., min_length=1, max_length=200)
    cle_historique: str = Field(..., min_length=1, max_length=200)
    statut: Literal["proposee", "validee", "refusee"]
    commentaire: str = Field("", max_length=500)
    nom_ao: str | None = Field(None, max_length=300)


def page_statique(request: Request, nom: str, plus: dict | None = None) -> Response:
    """Même règle que serveur.page_statique : revalidation à chaque visite, 304 si rien n'a changé."""
    chemin = STATIQUE / nom
    st = chemin.stat()
    etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
    entetes = {"Cache-Control": "no-cache", "ETag": etag, **(plus or {})}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=entetes)
    return FileResponse(chemin, headers=entetes)

STYLE = """<style>
:root{--fond:#f3f4f6;--surface:#fff;--bord:#dde1e7;--texte:#111827;--doux:#555e6c;--accent:#1f4f8f;
 --sur-accent:#fff;--rouge:#b3261e;--vert:#0f6a3e;--focus:#2563eb;color-scheme:light;
 --police:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
 --mono:ui-monospace,"Cascadia Mono","SF Mono",Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--fond:#0d1117;--surface:#161b22;
 --bord:#2b333e;--texte:#e8ebef;--doux:#9ca6b4;--accent:#7fb2f0;--sur-accent:#0b1320;--rouge:#f28b82;
 --vert:#5cc98f;--focus:#7cb0ff;color-scheme:dark}}
:root[data-theme="dark"]{--fond:#0d1117;--surface:#161b22;--bord:#2b333e;--texte:#e8ebef;--doux:#9ca6b4;
 --accent:#7fb2f0;--sur-accent:#0b1320;--rouge:#f28b82;--vert:#5cc98f;--focus:#7cb0ff;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--fond);color:var(--texte);
 font:15px/1.6 var(--police);padding:20px}
main{background:var(--surface);border:1px solid var(--bord);border-radius:14px;padding:28px;
 width:min(520px,100%)}
h1{font-size:1.25rem;margin:0 0 6px}p{margin:0 0 16px;color:var(--doux)}
label{display:block;font-size:.8125rem;color:var(--doux);margin-bottom:6px}
input{width:100%;font:inherit;padding:11px 12px;border:1px solid var(--bord);border-radius:8px;
 background:var(--fond);color:var(--texte);margin-bottom:16px}
input:focus-visible,button:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
button{width:100%;font:inherit;font-weight:600;padding:11px;border:none;border-radius:8px;
 background:var(--accent);color:var(--sur-accent);cursor:pointer}
.erreur{color:var(--rouge);font-size:.875rem;margin-bottom:14px}
table{border-collapse:collapse;width:100%;font-size:.875rem}
td,th{text-align:left;padding:6px 8px;border-bottom:1px solid var(--bord)}
th{color:var(--doux);font-weight:600}.mono{font-family:var(--mono)}
</style>
<script>try{const t=localStorage.getItem('pv-theme');if(t==='light'||t==='dark')document.documentElement.dataset.theme=t}catch(e){}</script>"""

PAGE_ENTRER = ("""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<title>Copilote — accès</title>""" + STYLE + """</head><body><main>
<h1>Copilote de soumission</h1><p>Accès réservé : entrez votre code personnel.</p>{erreur}
<form method="post" action="/copilote/entrer">
<label for="code">Code d'accès</label>
<input id="code" name="code" type="password" autocomplete="current-password" required autofocus>
<button type="submit">Entrer</button></form></main></body></html>""")

PAGE_ACCUEIL = ("""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<title>Copilote de soumission</title>""" + STYLE + """</head><body><main>
<h1>Copilote de soumission</h1>
<p>Socle en place — connecté en tant que <strong id="auteur">…</strong>.</p>
<table><thead><tr><th>Base</th><th>Accès</th><th>Taille</th><th>Contenu</th></tr></thead>
<tbody id="bases"><tr><td colspan="4">Chargement…</td></tr></tbody></table>
</main><script>
fetch('/api/copilote/etat').then(r => r.json()).then(e => {
  document.getElementById('auteur').textContent = e.auteur;
  const ligne = (nom, b) => { const tr = document.createElement('tr');
    [nom, b.mode, b.existe ? (b.taille_mo + ' Mo') : 'absente',
     b.contenu == null ? '—' : b.contenu].forEach(t => {
      const td = document.createElement('td'); td.textContent = t; tr.appendChild(td); }); return tr; };
  const corps = document.getElementById('bases'); corps.replaceChildren();
  Object.entries(e.bases).forEach(([nom, b]) => corps.appendChild(ligne(nom, b)));
}).catch(() => { document.getElementById('auteur').textContent = 'erreur de chargement'; });
</script></body></html>""")


class QualifEntree(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    classe: str = Field(..., min_length=1, max_length=10)


class CoutFamilleEntree(BaseModel):
    famille: str = Field(..., max_length=60)
    cout: float | None = None


class ProfilEntree(BaseModel):
    """Notre entreprise (hors partenaires). Les pourcentages sont des fractions : 0,05 = 5 %."""
    marge_min: float | None = None
    cout_defaut: float | None = None
    plan_charge_max: int | None = Field(None, ge=0, le=1000)
    frais_dossier: float | None = Field(None, ge=0, le=1e9)          # étape D2 : frais fixes de soumission
    caution_taux_mois: float | None = Field(None, ge=0, le=1)
    caution_duree_mois: float | None = Field(None, ge=0, le=120)
    qualifs: list[QualifEntree] = Field(default_factory=list, max_length=80)
    regions: list[str] = Field(default_factory=list, max_length=20)
    familles: list[str] = Field(default_factory=list, max_length=40)
    couts_famille: list[CoutFamilleEntree] = Field(default_factory=list, max_length=40)


class PartenaireEntree(BaseModel):
    nom: str = Field(..., min_length=1, max_length=120)
    type: Literal["groupement", "sous_traitant", "fournisseur"]
    specialite: str = Field("", max_length=200)
    qualifs: list[QualifEntree] = Field(default_factory=list, max_length=40)
    effet_cout: float = 0.0
    effet_cout_unite: Literal["pct", "dh"] = "pct"
    commentaire: str = Field("", max_length=500)


class SoumissionEntree(BaseModel):
    """« J'ai soumissionné » : l'auteur vient de la session. L'estimation, la date limite, l'objet et l'acheteur sont
    relus dans l'AO par le serveur."""
    ref_annonce: str = Field(..., min_length=1, max_length=120)
    lot: str | None = Field(None, max_length=40)
    prix_depose: float = Field(..., gt=0)
    cout: float = Field(..., gt=0)
    scenario: Literal["seul", "groupement", "sous_traitance"]
    partenaire: str = Field("", max_length=120)
    decision: str = Field("", max_length=20)
    instantane: dict = Field(default_factory=dict)
    commentaire: str = Field("", max_length=500)


def _etat_base(chemin: Path, mode: str, requete: str | None, ouvrir) -> dict:
    """Existence, taille et un compte indicatif, sans jamais lever : c'est un tableau de bord."""
    etat = {"mode": mode, "existe": Path(chemin).exists(), "taille_mo": None, "contenu": None}
    if not etat["existe"]:
        return etat
    etat["taille_mo"] = round(Path(chemin).stat().st_size / 1e6, 1)
    if requete:
        try:
            db = ouvrir()
            try:
                etat["contenu"] = f"{db.execute(requete).fetchone()[0]}"
            finally:
                db.close()
        except (sqlite3.Error, OSError):
            etat["contenu"] = "illisible"
    return etat


def creer_routeur(secret: bytes, base: Path | str, ao_base: Path | str,
                  limiter=None, journaliser=None) -> APIRouter:
    """Le routeur du copilote. `secret` est celui de serveur.py, `base` et `ao_base` ses deux bases.

    `limiter(nom, ip) -> bool` est le compteur de requêtes de serveur.py (par nom et par adresse IP) ;
    `journaliser(request, session, action, details)` écrit dans son journal des visiteurs, adresse IP
    comprise. Sans eux (scripts, tests) les routes visiteur ne sont ni comptées ni journalisées.
    """
    bases.definir_sources(base, ao_base)
    garde_code = acces.garde(secret)

    def garde_visiteur(request: Request) -> dict:
        """Le cookie visiteur suffit : 401 pour l'API, retour à l'accueil pour la page. Compte la requête."""
        s = acces.session_visiteur(secret, request)
        if not s:
            if request.url.path.startswith("/api/"):
                raise HTTPException(401, "Session expirée")
            raise HTTPException(302, "Session expirée", headers={"Location": "/"})
        if limiter and not limiter(s["n"], acces.adresse(request)):
            raise HTTPException(429, "Trop de requêtes, réessayez plus tard.")
        return s

    def garde(request: Request) -> dict:
        """Les routes « protégées » : le code COPILOTE_ACCES si config.code_exige(), sinon le cookie
        visiteur seul (compté dans les limites comme les autres routes visiteur)."""
        if config.code_exige():
            return garde_code(request)
        s = garde_visiteur(request)
        return {"nom": s["n"], "visiteur": s["n"]}

    def garde_prive(request: Request) -> dict:
        """Les quatre parties de l'étape D (entreprise, décision, soumissions, suivi) : le code COPILOTE_ACCES si
        COPILOTE_PRIVE=1 (à activer avant d'ouvrir le site à des clients) ; sinon comme le reste du copilote."""
        if config.prive():
            return garde_code(request)
        return garde(request)

    def noter(request: Request, session: dict, action: str, details: str = "") -> None:
        if journaliser:
            try:
                journaliser(request, session, action, details)
            except Exception as e:                              # noqa: BLE001 : un journal en panne ne bloque rien
                print(f"[copilote] journal non écrit : {e}", flush=True)

    public = APIRouter()
    visiteur = APIRouter(dependencies=[Depends(garde_visiteur)])
    protege = APIRouter(dependencies=[Depends(garde)])
    prive = APIRouter(dependencies=[Depends(garde_prive)])

    @public.get("/copilote/entrer", response_class=HTMLResponse)
    def entrer_page(request: Request, e: str = ""):
        if not acces.session_visiteur(secret, request):
            return RedirectResponse("/", 302)
        if not config.code_exige() or acces.session_copilote(secret, request):
            return RedirectResponse("/copilote", 302)
        erreur = '<p class="erreur">Code refusé.</p>' if e else ""
        return HTMLResponse(PAGE_ENTRER.replace("{erreur}", erreur),
                            headers={"Cache-Control": "no-store"})

    @public.post("/copilote/entrer")
    def entrer(request: Request, code: str = Form(...)):
        if not acces.session_visiteur(secret, request):
            return RedirectResponse("/", 302)
        if not acces.comptes():
            return PlainTextResponse("COPILOTE_ACCES n'est pas défini sur le serveur.", 503)
        ip = acces.adresse(request)
        if acces.bloque(ip):
            return PlainTextResponse("Trop d'essais, réessayez dans quelques minutes.", 429)
        nom = acces.identifier(code)
        if nom is None:
            acces.noter_echec(ip)
            return RedirectResponse("/copilote/entrer?e=1", 303)
        reponse = RedirectResponse("/copilote", 303)
        reponse.set_cookie(acces.COOKIE_COPILOTE, acces.cookie_copilote(secret, nom),
                           max_age=config.DUREE_SESSION, httponly=True, samesite="lax",
                           secure=request.url.scheme == "https")
        return reponse

    @protege.get("/copilote", response_class=HTMLResponse)
    def accueil():
        return HTMLResponse(PAGE_ACCUEIL, headers={"Cache-Control": "no-store"})

    @protege.get("/api/copilote/etat")
    def etat(session: dict = Depends(garde)):
        # Ouvrir les deux bases du copilote les crée si elles n'existent pas encore : c'est ici,
        # et non au démarrage du serveur, qu'on vérifie que le volume accepte l'écriture.
        for ouvrir in (bases.calcul, bases.retours):
            try:
                ouvrir().close()
            except (sqlite3.Error, OSError):
                pass
        return JSONResponse({
            "auteur": session["nom"],
            "bases": {
                "pv_travaux.db": _etat_base(bases.chemin_historique(), "lecture seule",
                                            "SELECT COUNT(*) || ' marchés' FROM marches WHERE principale = 1",
                                            bases.historique),
                "ao_ouverts.db": _etat_base(bases.chemin_ao(), "lecture seule",
                                            "SELECT COUNT(*) || ' appels' FROM appels_ouverts",
                                            bases.ao_ouverts),
                "copilote_calcul.db": _etat_base(config.COPILOTE_CALCUL, "lecture-écriture",
                                                 "SELECT COUNT(*) || ' tables'"
                                                 " FROM sqlite_master WHERE type = 'table'",
                                                 bases.calcul),
                "copilote_retours.db": _etat_base(config.COPILOTE_RETOURS, "lecture-écriture",
                                                  "SELECT COUNT(*) || ' tables'"
                                                  " FROM sqlite_master WHERE type = 'table'",
                                                  bases.retours),
            },
        }, headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------ étape 3 : groupes
    @visiteur.get("/copilote/groupes")
    def page_groupes(request: Request, session: dict = Depends(garde_visiteur)):
        noter(request, session, "groupes_page")
        return page_statique(request, "copilote_groupes.html", NOINDEX)

    @visiteur.get("/copilote/groupes_calcul.js")
    def script_calcul(request: Request):
        """Le calcul de la page des groupes (JavaScript natif), revalidé à chaque visite comme la page."""
        return page_statique(request, "groupes_calcul.js")

    @protege.get("/api/copilote/moi")
    def moi(session: dict = Depends(garde)):
        """Réponse légère pour la barre du haut : 200 si le visiteur a l'accès copilote, 401 sinon."""
        return JSONResponse({"nom": session["nom"]}, headers=SANS_CACHE)

    @visiteur.get("/api/copilote/groupes")
    def liste_groupes(q: str = Query("", max_length=100), tri: Literal[api_groupes.TRIS] = "score",
                      niveaux: str = Query("", max_length=60, pattern=r"^[a-z,]*$"),
                      page: int = Query(1, ge=1, le=100_000)):
        voulus = [n for n in niveaux.split(",") if n in api_groupes.FILTRES] or None
        with closing(bases.calcul()) as calc, closing(bases.retours()) as ret:
            return JSONResponse(api_groupes.lister(calc, ret, q, tri, voulus, page), headers=SANS_CACHE)

    @visiteur.get("/api/copilote/societes")
    def chercher_societes(q: str = Query("", max_length=100),
                          limite: int = Query(api_groupes.MAX_RECHERCHE, ge=1, le=50)):
        """Toutes les sociétés de la base (table societes), pas seulement celles d'un groupe."""
        with closing(bases.calcul()) as calc:
            return JSONResponse(api_groupes.chercher_societes(calc, q, limite), headers=SANS_CACHE)

    @visiteur.get("/api/copilote/societe/{cle}/liens")
    def liens_societe(request: Request, cle: str = ParamChemin(pattern=r"^[a-z0-9]{1,200}$"),
                      session: dict = Depends(garde_visiteur)):
        """La fiche d'une société : présentes quand elle gagne, sociétés qu'elle accompagne,
        concurrents directs, autres présences à vérifier."""
        try:
            with closing(bases.historique()) as hist, closing(bases.calcul()) as calc,                     closing(bases.retours()) as ret:
                f = fiche_societe.fiche(hist, calc, ret, cle)
        except FileNotFoundError as e:
            raise HTTPException(503, str(e)) from None
        if f is None:
            raise HTTPException(404, "Société introuvable")
        noter(request, session, "groupes_societe", cle)
        return JSONResponse(f, headers=SANS_CACHE)

    donnees_en_memoire: "OrderedDict[tuple, tuple[bytes, bytes]]" = OrderedDict()

    @visiteur.get("/api/groupes/societe/{cle}/donnees")
    def donnees_societe(request: Request, cle: str = ParamChemin(pattern=r"^[a-z0-9]{1,200}$"),
                        session: dict = Depends(garde_visiteur)):
        """Les données brutes d'une société, pour le calcul fait dans le navigateur. Compressées (gzip)
        et gardées en mémoire tant que l'historique, les fusions, le calcul des groupes et les avis de
        cette société ne changent pas ; l'ETag permet au navigateur de ne rien retélécharger."""
        try:
            st = bases.chemin_historique().stat()
        except OSError:
            raise HTTPException(503, "Historique indisponible") from None
        fusions = _fusions.charger()
        with closing(bases.calcul()) as calc, closing(bases.retours()) as ret:
            if not api_groupes._prets(calc):
                raise HTTPException(409, "Aucun calcul de groupes : lancez python -m copilote.recalculer groupes.")
            groupes_mod.preparer_retours(ret)
            avis = ret.execute("SELECT COUNT(*), MAX(id) FROM avis_groupes WHERE cle_a = ? OR cle_b = ?",
                               (cle, cle)).fetchone()
            version = (autour_societe.FORMAT, cle, st.st_mtime_ns, st.st_size, api_groupes._meta(calc)["cree_le"],
                       tuple(sorted(fusions.items())), tuple(avis))
            etag = '"' + hashlib.sha1(repr(version).encode()).hexdigest()[:20] + '"'
            entetes = {"Cache-Control": "private, no-cache", "ETag": etag, "Vary": "Accept-Encoding"}
            if request.headers.get("if-none-match") == etag:
                return Response(status_code=304, headers=entetes)
            gardee = donnees_en_memoire.get(version)
            if gardee is None:
                try:
                    with closing(bases.historique()) as hist:
                        d = autour_societe.donnees(hist, calc, ret, cle, fusions)
                except FileNotFoundError as e:
                    raise HTTPException(503, str(e)) from None
                if d is None:
                    raise HTTPException(404, "Société introuvable")
                brut = json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()
                gardee = (brut, gzip.compress(brut, 6))
                donnees_en_memoire[version] = gardee
                while len(donnees_en_memoire) > MAX_DONNEES_EN_MEMOIRE:
                    donnees_en_memoire.popitem(last=False)
            else:
                donnees_en_memoire.move_to_end(version)
        noter(request, session, "groupes_societe", cle)
        if "gzip" in request.headers.get("accept-encoding", ""):
            return Response(gardee[1], media_type="application/json",
                            headers={**entetes, "Content-Encoding": "gzip"})
        return Response(gardee[0], media_type="application/json", headers=entetes)

    @visiteur.get("/api/copilote/famille/{empreinte}")
    def une_famille(empreinte: str = ParamChemin(pattern=r"^[0-9a-f]{8,64}$")):
        with closing(bases.calcul()) as calc, closing(bases.retours()) as ret:
            f = api_groupes.famille(calc, ret, empreinte)
        if f is None:
            raise HTTPException(404, "Famille introuvable")
        return JSONResponse(f, headers=SANS_CACHE)

    @visiteur.get("/api/copilote/groupe/{gid}")
    def un_groupe(gid: int):
        with closing(bases.calcul()) as calc, closing(bases.retours()) as ret:
            f = api_groupes.fiche(calc, ret, gid)
        if f is None:
            raise HTTPException(404, "Groupe introuvable")
        return JSONResponse(f, headers=SANS_CACHE)

    @visiteur.get("/api/copilote/avis")
    def liste_avis(limite: int = Query(50, ge=1, le=200)):
        with closing(bases.calcul()) as calc, closing(bases.retours()) as ret:
            return JSONResponse({"avis": api_groupes.derniers_avis(calc, ret, limite)}, headers=SANS_CACHE)

    @visiteur.post("/api/copilote/avis")
    def donner_avis(request: Request, avis: AvisEntree, session: dict = Depends(garde_visiteur)):
        # L'auteur est le nom de la session visiteur : il ne vient jamais de la requête.
        try:
            with closing(bases.calcul()) as calc, closing(bases.retours()) as ret:
                r = api_groupes.enregistrer_avis(calc, ret, session["n"], avis.reponse, avis.commentaire,
                                                 avis.groupe, avis.cle_a, avis.cle_b, avis.ajout)
        except api_groupes.ErreurAvis as e:
            raise HTTPException(e.statut, str(e))
        noter(request, session, "groupes_avis",
              f"{avis.reponse} {avis.cle_a or ''} {avis.cle_b or ''} groupe={avis.groupe}"[:200])
        return JSONResponse(r, headers=SANS_CACHE)

    # ------------------------------------------------------------------ étape 4 : marchés similaires
    @protege.get("/api/copilote/similaires/{ref_annonce}")
    def similaires(ref_annonce: str, lot: str | None = Query(None, max_length=40),
                   poids: str | None = Query(None, max_length=300)):
        """Les 50 marchés les plus proches d'un AO ouvert. `poids` = « acheteur:50,montant:5 » (essais)."""
        try:
            with closing(bases.calcul()) as calc, closing(bases.retours()) as ret, closing(bases.ao_ouverts()) as ao:
                r = api_similaires.analyser(ref_annonce, lot, poids, ouvrir_historique=bases.historique,
                                            chemin_historique=bases.chemin_historique(), ao=ao, calc=calc, ret=ret)
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))
        except api_similaires.ErreurAnalyse as e:
            return JSONResponse({"detail": str(e), **e.extra}, status_code=e.statut, headers=SANS_CACHE)
        return JSONResponse(r, headers=SANS_CACHE)

    @protege.get("/api/copilote/acheteurs")
    def chercher_acheteurs(q: str = Query("", max_length=100), limite: int = Query(20, ge=1, le=50)):
        """Cherche un acheteur de l'historique par son nom (pour saisir une correspondance à la main)."""
        mots = acheteurs.noyau(q).split()
        with closing(bases.historique()) as hist:
            connus = api_similaires._connus(hist, similarite._cle_fichier(bases.chemin_historique()))
        trouves = [c for c in connus if mots and all(m in acheteurs.plat(c["nom"]) for m in mots)]
        trouves.sort(key=lambda c: -c["marches"])
        return JSONResponse({"acheteurs": [{"cle": c["cle"], "nom": c["nom"], "marches": c["marches"],
                                            "type": c["type"]} for c in trouves[:limite]]}, headers=SANS_CACHE)

    @protege.get("/api/copilote/correspondances")
    def liste_correspondances(statut: Literal["proposee", "validee", "refusee"] | None = None,
                              cle_ao: str | None = Query(None, max_length=200)):
        with closing(bases.retours()) as ret:
            return JSONResponse({"correspondances": acheteurs.lister(ret, statut, cle_ao)}, headers=SANS_CACHE)

    @protege.post("/api/copilote/correspondance")
    def decider_correspondance(c: CorrespondanceEntree, session: dict = Depends(garde)):
        with closing(bases.historique()) as hist:
            connus = {x["cle"]: x for x in api_similaires._connus(hist, similarite._cle_fichier(
                bases.chemin_historique()))}
        if c.cle_historique not in connus:
            raise HTTPException(404, "Cet acheteur n'existe pas dans l'historique")
        with closing(bases.retours()) as ret:
            acheteurs.decider(ret, c.cle_ao, c.cle_historique, c.statut, session["nom"], c.commentaire,
                              c.nom_ao, connus[c.cle_historique]["nom"])
            ligne = acheteurs.lister(ret, cle_ao=c.cle_ao)
        return JSONResponse({"correspondances": ligne}, headers=SANS_CACHE)

    # ------------------------------------------------------------------ étape A : analyse d'un AO
    @protege.get("/copilote/analyse/{ref_annonce}")
    def page_analyse(request: Request, ref_annonce: str = ParamChemin(max_length=120)):
        """La page d'analyse ; elle lit ref_annonce dans son adresse et appelle l'API."""
        return page_statique(request, "copilote_analyse.html", NOINDEX)

    @protege.get("/copilote/analyse_calcul.js")
    def script_analyse(request: Request):
        return page_statique(request, "analyse_calcul.js")

    @protege.get("/copilote/simulateur.js")
    def script_simulateur(request: Request):
        """Le simulateur de l'ouverture des plis (étape C), copie de copilote/simulateur.py."""
        return page_statique(request, "simulateur.js")

    analyses_en_memoire: "OrderedDict[tuple, bytes]" = OrderedDict()

    def dossier_brut(ref_annonce: str, lot: str | None) -> bytes:
        """Le dossier d'analyse d'un AO (JSON), gardé en mémoire tant que l'AO, l'historique, les fusions et les
        coefficients ne changent pas. Fige la prévision du jour d'un vrai AO. Lève HTTPException / ErreurAnalyse."""
        try:
            st = bases.chemin_historique().stat()
        except OSError:
            raise HTTPException(503, "Historique indisponible") from None
        try:
            coef = probables.FICHIER.stat().st_mtime_ns
        except OSError:
            coef = None
        with closing(bases.calcul()) as calc, closing(bases.retours()) as ret, closing(bases.ao_ouverts()) as ao:
            maj = ao.execute("SELECT maj_le FROM appels_ouverts WHERE ref_annonce = ?", (ref_annonce,)).fetchone()
            version = (ref_annonce, lot, st.st_mtime_ns, st.st_size, coef, maj[0] if maj else None,
                       tuple(sorted(_fusions.charger().items())), date.today().isoformat())
            brut = analyses_en_memoire.get(version)
            if brut is None:
                r = analyse.analyser(ref_annonce, lot, ouvrir_historique=bases.historique,
                                     chemin_historique=bases.chemin_historique(), ao=ao, calc=calc, ret=ret)
                brut = json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode()
                analyses_en_memoire[version] = brut
                while len(analyses_en_memoire) > 16:
                    analyses_en_memoire.popitem(last=False)
            else:
                analyses_en_memoire.move_to_end(version)
            # Point 4 : une copie figée de la prévision d'un vrai AO, au plus une par jour. Un échec
            # d'écriture ne doit jamais empêcher d'afficher l'analyse.
            if not rejeu.est_un_rejeu(ref_annonce):
                try:
                    if not suivi.deja_fige(ret, ref_annonce, lot):
                        suivi.figer(ret, json.loads(brut))
                except sqlite3.Error as e:
                    print(f"[copilote] prévision de {ref_annonce} non figée : {e}", flush=True)
        return brut

    @protege.get("/api/copilote/analyse/{ref_annonce}")
    def analyse_ao(ref_annonce: str = ParamChemin(max_length=120), lot: str | None = Query(None, max_length=40)):
        """Le dossier d'analyse d'un AO : similaires, sociétés probables, groupes, nombre de concurrents."""
        try:
            brut = dossier_brut(ref_annonce, lot)
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))
        except api_similaires.ErreurAnalyse as e:
            return JSONResponse({"detail": str(e), **e.extra}, status_code=e.statut, headers=SANS_CACHE)
        return Response(brut, media_type="application/json", headers=SANS_CACHE)

    @protege.get("/api/copilote/analyse/{ref_annonce}/lots")
    def lots_ao(ref_annonce: str = ParamChemin(max_length=120)):
        """Les lots d'un AO (liste vide s'il n'est pas alloti) : la page d'analyse ouverte sans ?lot= les lit
        ici, au lieu d'appeler l'analyse sans lot (réponse 400)."""
        try:
            with closing(bases.ao_ouverts()) as ao:
                if ao.execute("SELECT 1 FROM appels_ouverts WHERE ref_annonce = ?", (ref_annonce,)).fetchone() is None:
                    raise HTTPException(404, "AO introuvable")
                lots = [{"lot": str(r["lot"]), "intitule": r["intitule"], "estimation": r["estimation"]}
                        for r in ao.execute("SELECT lot, intitule, estimation FROM appels_lots WHERE ref_annonce = ?"
                                            " ORDER BY rowid", (ref_annonce,))]
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))
        return JSONResponse({"ref_annonce": ref_annonce, "lots": lots}, headers=SANS_CACHE)

    @protege.get("/api/copilote/prevision/{ref_annonce}")
    def prevision(ref_annonce: str = ParamChemin(max_length=120), lot: str | None = Query(None, max_length=40)):
        """Les prévisions figées d'un vrai AO et, quand son PV est dans l'historique, « Prévu / Réel »."""
        try:
            mem = probables.memoire(bases.historique, bases.chemin_historique())
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))
        with closing(bases.retours()) as ret:
            e = suivi.etat(ret, mem, ref_annonce, lot)
        if e is None:
            raise HTTPException(404, "Aucune prévision figée pour cet AO")
        return JSONResponse(e, headers=SANS_CACHE)

    @protege.get("/api/copilote/rejeu/{ref_annonce}/verite")
    def verite(ref_annonce: str = ParamChemin(max_length=120), lot: str | None = Query(None, max_length=40)):
        """Ce qui s'est réellement passé pour un AO « REJEU- » (bloc repliable de la page d'analyse).
        Lu par verite_rejeu.py, jamais par le moteur."""
        with closing(bases.calcul()) as calc:
            v = verite_rejeu.pour_lot(calc, ref_annonce, lot)
        if v is None:
            raise HTTPException(404, "Pas de résultat connu pour cet AO")
        return JSONResponse(v, headers=SANS_CACHE)

    # ------------------------------------------------------------------ étape D : entreprise, décision, suivi
    @protege.get("/copilote/decision.js")
    def script_decision(request: Request):
        """La décision GO / À ÉTUDIER / NO-GO, copie JavaScript de copilote/decision.py (du code, pas des données)."""
        return page_statique(request, "decision.js")

    @prive.get("/copilote/entreprise")
    def page_entreprise(request: Request):
        return page_statique(request, "copilote_entreprise.html", NOINDEX)

    @prive.get("/copilote/suivi")
    def page_suivi(request: Request):
        return page_statique(request, "copilote_suivi.html", NOINDEX)

    @prive.get("/api/copilote/entreprise")
    def lire_entreprise(session: dict = Depends(garde_prive)):
        with closing(bases.retours()) as ret:
            return JSONResponse({"auteur": session["nom"], "profil": entreprise.lire(ret),
                                 "referentiel": entreprise.referentiel(), "journal": entreprise.journal(ret)},
                                headers=SANS_CACHE)

    @prive.put("/api/copilote/entreprise")
    def ecrire_entreprise(request: Request, p: ProfilEntree, session: dict = Depends(garde_prive)):
        with closing(bases.retours()) as ret:
            try:
                profil = entreprise.ecrire(ret, p.model_dump(), session["nom"])
            except entreprise.ProfilInvalide as e:
                raise HTTPException(422, str(e)) from None
            journal = entreprise.journal(ret)
        noter(request, session, "entreprise_profil")
        return JSONResponse({"profil": profil, "journal": journal}, headers=SANS_CACHE)

    @prive.post("/api/copilote/entreprise/partenaires")
    def ajouter_partenaire(request: Request, p: PartenaireEntree, session: dict = Depends(garde_prive)):
        with closing(bases.retours()) as ret:
            try:
                nouveau = entreprise.enregistrer_partenaire(ret, p.model_dump(), session["nom"])
            except entreprise.ProfilInvalide as e:
                raise HTTPException(422, str(e)) from None
        noter(request, session, "entreprise_partenaire", f"ajout {nouveau['nom']}")
        return JSONResponse(nouveau, headers=SANS_CACHE)

    @prive.put("/api/copilote/entreprise/partenaires/{pid}")
    def changer_partenaire(request: Request, p: PartenaireEntree, pid: int = ParamChemin(ge=1),
                           session: dict = Depends(garde_prive)):
        with closing(bases.retours()) as ret:
            try:
                nouveau = entreprise.enregistrer_partenaire(ret, p.model_dump(), session["nom"], pid)
            except entreprise.ProfilInvalide as e:
                raise HTTPException(422, str(e)) from None
            except LookupError:
                raise HTTPException(404, "Partenaire introuvable") from None
        noter(request, session, "entreprise_partenaire", f"changement {nouveau['nom']}")
        return JSONResponse(nouveau, headers=SANS_CACHE)

    @prive.delete("/api/copilote/entreprise/partenaires/{pid}")
    def retirer_partenaire(request: Request, pid: int = ParamChemin(ge=1), session: dict = Depends(garde_prive)):
        with closing(bases.retours()) as ret:
            try:
                entreprise.supprimer_partenaire(ret, pid, session["nom"])
            except LookupError:
                raise HTTPException(404, "Partenaire introuvable") from None
        noter(request, session, "entreprise_partenaire", f"retrait {pid}")
        return JSONResponse({"ok": True}, headers=SANS_CACHE)

    @prive.get("/api/copilote/decision/{ref_annonce}")
    def donnees_decision(ref_annonce: str = ParamChemin(max_length=120), lot: str | None = Query(None, max_length=40)):
        """Ce qui complète le dossier d'analyse pour l'étape ⑥ : notre profil, les qualifications de l'AO, l'historique
        de l'acheteur, le plan de charge, le délai, la soumission déjà enregistrée, les seuils et les phrases."""
        try:
            dossier = json.loads(dossier_brut(ref_annonce, lot))
            with closing(bases.ao_ouverts()) as ao, closing(bases.historique()) as hist, closing(bases.retours()) as ret:
                r = decision_donnees.donnees(dossier, ao, hist, ret)
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))
        except api_similaires.ErreurAnalyse as e:
            return JSONResponse({"detail": str(e), **e.extra}, status_code=e.statut, headers=SANS_CACHE)
        return JSONResponse(r, headers=SANS_CACHE)

    @prive.post("/api/copilote/soumissions")
    def soumettre(request: Request, s: SoumissionEntree, session: dict = Depends(garde_prive)):
        """« J'ai soumissionné » : l'estimation, la date limite, l'objet et l'acheteur sont relus dans l'AO."""
        try:
            with closing(bases.ao_ouverts()) as ao:
                d = api_similaires.lire_ao(ao, s.ref_annonce, s.lot)
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))
        except api_similaires.ErreurAnalyse as e:
            raise HTTPException(e.statut, str(e)) from None
        ligne, lot = d["ligne"], d["lot"]
        estimation = (lot or {}).get("estimation") or ligne.get("estimation")
        if not estimation:
            raise HTTPException(422, "Cet AO n'a pas d'estimation : impossible de situer le prix déposé")
        with closing(bases.retours()) as ret:
            try:
                r = soumissions.enregistrer(ret, {
                    **s.model_dump(), "lot": s.lot or "", "estimation": estimation, "date_limite": ligne.get("date_limite"),
                    "objet": ligne.get("objet"), "acheteur": ligne.get("acheteur")}, session["nom"])
            except soumissions.SoumissionInvalide as e:
                raise HTTPException(422, str(e)) from None
        noter(request, session, "soumission", f"{s.ref_annonce}{':' + s.lot if s.lot else ''}")
        return JSONResponse(r, headers=SANS_CACHE)

    @prive.get("/api/copilote/suivi")
    def donnees_suivi():
        try:
            mem = probables.memoire(bases.historique, bases.chemin_historique())
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))
        with closing(bases.retours()) as ret, closing(bases.calcul()) as calc:
            r = suivi_page.tableau(ret, lambda ref, lot: verite_rejeu.pour_lot(calc, ref, lot), mem)
        return JSONResponse(r, headers=SANS_CACHE)

    def prechauffer() -> None:
        """Au démarrage, en arrière-plan : l'index de similarité et les victoires de chaque société
        (la première fiche ouverte les paierait sinon). Ne bloque ni ne fait échouer le serveur si
        l'historique n'est pas encore là."""
        def travail():
            try:
                with closing(bases.calcul()) as calc:
                    similarite.moteur(bases.historique, bases.chemin_historique(), calc)
            except Exception as e:                              # noqa: BLE001 : jamais fatal au démarrage
                print(f"[copilote] index de similarité non préchargé : {e}", flush=True)
            try:
                with closing(bases.historique()) as hist:
                    fiche_societe.victoires_par_societe(hist, _fusions.charger())
            except Exception as e:                              # noqa: BLE001
                print(f"[copilote] victoires par société non préchargées : {e}", flush=True)
            try:
                with closing(bases.historique()) as hist:
                    autour_societe.unites_par_societe(hist, _fusions.charger())
            except Exception as e:                              # noqa: BLE001
                print(f"[copilote] unités par société non préchargées : {e}", flush=True)
            try:
                probables.memoire(bases.historique, bases.chemin_historique())
            except Exception as e:                              # noqa: BLE001
                print(f"[copilote] mémoire des sociétés probables non préchargée : {e}", flush=True)
        import threading
        threading.Thread(target=travail, name="copilote-prechauffage", daemon=True).start()

    routeur = APIRouter()
    routeur.add_event_handler("startup", prechauffer)
    routeur.include_router(public)
    routeur.include_router(visiteur)
    routeur.include_router(protege)
    routeur.include_router(prive)
    return routeur
