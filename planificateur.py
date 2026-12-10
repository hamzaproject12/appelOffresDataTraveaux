"""Lance la mise à jour une fois par jour, à côté du serveur, dans le même conteneur.

Railway ne fournit pas de cron pour un service web : on tient donc l'horloge nous-mêmes. Ce
programme tourne en arrière-plan pendant que uvicorn sert les pages, et il ne fait presque rien :
il dort, il regarde l'heure, et une fois par jour il appelle maj_quotidienne.py.

Tout passe par les journaux de Railway — la sonde du portail au démarrage, l'heure du prochain
réveil, chaque nouveau PV trouvé. C'est la seule fenêtre sur ce qui se passe dans le pod.

Réglages (variables d'environnement) :

    MAJ_ACTIVE=non    n'arme pas le planificateur du tout : aucune sonde, aucune mise à jour,
                      le serveur sert la base en place. Valeurs acceptées : non, false, 0, off, no.
                      Variable absente = comportement habituel. Mise à jour à la main :
                      python planificateur.py --une-fois
    MAJ_AUTO=0        n'exécute rien, sonde le portail au démarrage et s'arrête là
    MAJ_HEURE=03:30   heure de la mise à jour, UTC (défaut 03:30 ; conseillé 11:00, le portail ne
                      répond pas la nuit depuis Railway)
    MAJ_ESSAIS=6      si la sonde échoue, nouvel essai toutes les heures, au plus ce nombre d'essais par jour
    MAJ_BASE=travaux  passé à maj_quotidienne.py en --base ; vide pour les services
    MAJ_JOURS=45      fenêtre de recherche des nouvelles consultations
    MAJ_FILS=2        requêtes simultanées vers le portail (rester bas depuis un hébergeur)
    DONNEES=/data     racine des données ; BASE=/data/pv_travaux.db pour la base servie
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ICI = Path(__file__).resolve().parent
DONNEES = Path(os.environ.get("DONNEES") or ICI.parent)
MARQUE = DONNEES / "derniere_maj.txt"
MARQUE_GROUPES = DONNEES / "derniere_maj_groupes.txt"
SONDE_EN_ECHEC = 3          # code de sortie de maj_quotidienne.py quand le portail ne répond pas
INTERVALLE_ESSAI = 3600     # secondes entre deux essais quand la sonde échoue


def dire(*mots) -> None:
    print(f"[maj {datetime.now(timezone.utc):%d/%m/%Y %H:%M:%S} UTC]", *mots, flush=True)


def heure_voulue() -> tuple[int, int]:
    brut = os.environ.get("MAJ_HEURE", "03:30")
    try:
        h, m = brut.split(":")
        return max(0, min(23, int(h))), max(0, min(59, int(m)))
    except ValueError:
        dire(f"MAJ_HEURE={brut!r} illisible, on prend 03:30")
        return 3, 30


def dernier_jour() -> str:
    try:
        return MARQUE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def noter(jour: str) -> None:
    try:
        MARQUE.parent.mkdir(parents=True, exist_ok=True)
        MARQUE.write_text(jour, encoding="utf-8")
    except OSError as e:
        dire(f"impossible d'écrire {MARQUE} : {e} — la mise à jour pourrait se répéter")


def empreinte(chemin) -> str:
    """Les 16 premiers caractères du SHA-256 d'un fichier : de quoi reconnaître une archive.

    On ne peut pas se fier aux dates : Docker attribue aux fichiers copiés dans l'image la date
    du clone, pas celle du commit, si bien qu'une archive inchangée paraît neuve à chaque
    construction. Le contenu, lui, ne mentit pas.
    """
    import hashlib
    h = hashlib.sha256()
    try:
        with open(chemin, "rb") as f:
            for bloc in iter(lambda: f.read(1 << 20), b""):
                h.update(bloc)
    except OSError:
        return ""
    return h.hexdigest()[:16]


def appeler(*arguments: str) -> int:
    """Appelle maj_quotidienne.py et recopie sa sortie ligne à ligne dans le journal du pod."""
    commande = [sys.executable, "-u", str(ICI / "maj_quotidienne.py"), *arguments]
    base = os.environ.get("MAJ_BASE", "").strip()
    if base:
        commande += ["--base", base]
    try:
        p = subprocess.Popen(commande, cwd=ICI, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, bufsize=1)
    except OSError as e:
        dire(f"impossible de lancer la mise à jour : {e}")
        return -1
    for ligne in p.stdout:
        print(ligne.rstrip(), flush=True)
    return p.wait()


def essais_voulus() -> int:
    try:
        return max(1, min(24, int(os.environ.get("MAJ_ESSAIS", "6"))))
    except ValueError:
        return 6


def essais_du_jour(lancer, dormir=time.sleep, essais: int = 6, intervalle: int = INTERVALLE_ESSAI) -> tuple[int, int]:
    """Lance la mise à jour ; tant que la sonde échoue (code SONDE_EN_ECHEC), retente toutes les `intervalle`
    secondes, `essais` fois au plus en tout. Un autre code (succès ou autre échec) arrête les essais.
    Renvoie (dernier code, nombre d'essais faits)."""
    code = SONDE_EN_ECHEC
    for k in range(1, essais + 1):
        code = lancer()
        if code != SONDE_EN_ECHEC:
            return code, k
        if k < essais:
            dire(f"portail injoignable (essai {k} sur {essais}) : nouvel essai dans {intervalle // 60} min")
            dormir(intervalle)
    dire(f"portail injoignable après {essais} essais : prochain essai demain à l'heure prévue")
    return code, essais


def recalcul_hebdomadaire() -> None:
    """Groupes de présence commune du copilote, recalculés si le dernier calcul a 7 jours ou plus.

    Lancé après la mise à jour quotidienne, dans un processus à part : un échec est écrit dans le
    journal et retenté le lendemain, sans rien bloquer d'autre.
    """
    try:
        dernier = datetime.fromisoformat(MARQUE_GROUPES.read_text(encoding="utf-8").strip())
        if datetime.now(timezone.utc).date() - dernier.date() < timedelta(days=7):
            return
    except (OSError, ValueError):
        pass
    commande = [sys.executable, "-u", "-m", "copilote.recalculer", "groupes"]
    try:
        p = subprocess.Popen(commande, cwd=ICI, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, bufsize=1)
    except OSError as e:
        dire(f"impossible de lancer le recalcul des groupes : {e}")
        return
    for ligne in p.stdout:
        print(ligne.rstrip(), flush=True)
    code = p.wait()
    dire(f"recalcul hebdomadaire des groupes terminé, code {code}")
    if code == 0:
        try:
            MARQUE_GROUPES.write_text(datetime.now(timezone.utc).date().isoformat(), encoding="utf-8")
        except OSError as e:
            dire(f"impossible d'écrire {MARQUE_GROUPES} : {e}")


def amorcer_donnees() -> None:
    """Déverse l'archive JSON du dépôt sur le volume, la première fois seulement.

    Le pod ne peut pas reconstruire la base sans les extraits de PV déjà collectés : les
    retélécharger prendrait plus d'une journée. Ils voyagent donc une fois dans l'image, et
    le volume prend le relais — c'est lui qui s'enrichit ensuite, jour après jour.
    """
    archive = ICI / "amorce.tar.gz"
    if not archive.exists():
        dire(f"RIEN À DÉPLIER : {archive.name} n'est pas dans l'image.")
        return
    # Le témoin est un fichier que l'amorçage pose lui-même : il ne dépend pas de ce que
    # contient l'archive. Le dossier Services, par exemple, n'a pas de parametres.json — s'en
    # servir de témoin ferait redéplier 144 Mo à chaque redémarrage, par-dessus les JSON que
    # le pod venait de collecter, et remettrait les compteurs de relance à zéro.
    temoin = DONNEES / ".amorce_faite"
    # Le témoin retient l'empreinte de l'archive qu'il a dépliée. Un simple témoin de passage
    # ne suffisait pas : quand on déploie une récolte modifiée, le volume gardait les anciens
    # extraits, et la reconstruction nocturne les reprenait — effaçant du site tout ce que la
    # nouvelle récolte avait apporté. En comparant les empreintes, une archive inchangée n'est
    # jamais redépliée, et une archive nouvelle l'est toujours.
    actuelle = empreinte(archive)
    posee = ""
    if temoin.exists():
        try:
            posee = temoin.read_text(encoding="utf-8").strip().split()[-1]
        except (OSError, IndexError):
            posee = ""
    if posee and actuelle and posee == actuelle:
        return
    if not archive.exists():
        dire(f"RIEN À RECONSTRUIRE : {DONNEES} est vide et {archive.name} n'est pas dans l'image.")
        dire("Le site sert la base déployée, mais la mise à jour quotidienne ne peut pas tourner.")
        dire("Sur le PC : preparer_amorce.ps1, puis git add amorce.tar.gz et vérifie que le")
        dire("Dockerfile contient bien « COPY *.gz ./ » et non le seul nom de la base.")
        return
    import tarfile
    dire(f"{'premier démarrage' if not posee else 'archive renouvelée'} : dépliage de"
         f" {archive.name} "
         f"({archive.stat().st_size / 1e6:.0f} Mo) vers {DONNEES}")
    debut = time.time()
    try:
        DONNEES.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "r:gz") as t:
            # filter="data" refuse les chemins absolus et les liens qui sortiraient du volume.
            # C'est le comportement que Python imposera de toute façon, et il supprime
            # l'avertissement vu au premier démarrage.
            t.extractall(DONNEES, filter="data")
    except (OSError, tarfile.TarError) as e:
        dire(f"dépliage impossible : {e}")
        return
    extraits = len(list((DONNEES / "extraits").glob("*.json"))) if (DONNEES / "extraits").is_dir() else 0
    try:
        temoin.write_text(f"{datetime.now(timezone.utc).isoformat()} {actuelle}",
                          encoding="utf-8")
    except OSError as e:
        dire(f"ATTENTION : {temoin} non écrit ({e}) — l'archive serait redéployée au prochain départ")
    dire(f"archive dépliée en {time.time() - debut:.0f} s — {extraits} extraits sur le volume")


def maj_programmee() -> bool:
    """Le planificateur doit-il s'armer ? MAJ_ACTIVE=non / false / 0 / off / no dit non.

    Variable absente, on garde le comportement d'avant : personne n'est surpris par ce réglage.
    """
    brut = os.environ.get("MAJ_ACTIVE")
    return brut is None or brut.strip().lower() not in {"non", "false", "0", "off", "no"}


def arguments_maj() -> list[str]:
    return ["--jours", os.environ.get("MAJ_JOURS", "45"),
            "--fils", os.environ.get("MAJ_FILS", "2")]


def une_fois() -> int:
    """Une seule mise à jour, maintenant, puis on rend la main (python planificateur.py --une-fois).

    Exactement le travail d'une journée du planificateur : amorçage du volume si besoin,
    collecte avec ses essais, marque du jour, recalcul hebdomadaire des groupes.
    """
    dire("mise à jour lancée à la main (--une-fois)")
    amorcer_donnees()
    debut = time.time()
    jour = datetime.now(timezone.utc).date().isoformat()
    code, essais = essais_du_jour(lambda: appeler(*arguments_maj()), essais=essais_voulus())
    noter(jour)
    dire(f"mise à jour terminée en {(time.time() - debut) / 60:.0f} min, code {code}, {essais} essai(s)")
    recalcul_hebdomadaire()
    return code


def tourner() -> None:
    if not maj_programmee():
        dire(f"planificateur désactivé (MAJ_ACTIVE={os.environ.get('MAJ_ACTIVE')!s}) — "
             "la base en place reste servie")
        dire("mise à jour à la main : python planificateur.py --une-fois")
        return
    heure, minute = heure_voulue()
    base = os.environ.get("MAJ_BASE", "").strip() or "services"
    dire(f"planificateur en route — base « {base} », mise à jour à {heure:02d}:{minute:02d} UTC")
    dire(f"données dans {DONNEES}, base servie {os.environ.get('BASE', '(à côté du serveur)')}")
    amorcer_donnees()

    # La sonde répond à la seule question qu'on ne peut pas trancher d'avance : le portail
    # marocain accepte-t-il les requêtes d'un hébergeur étranger ?
    code = appeler("--sonde")
    if code != 0:
        dire("Le portail ne répond pas depuis ce conteneur. Le site continue de servir la base")
        dire("déjà déployée ; la collecte devra tourner ailleurs. Mets MAJ_AUTO=0 pour arrêter")
        dire("ces tentatives, et lance la mise à jour depuis ton PC.")

    if os.environ.get("MAJ_AUTO", "1") == "0":
        dire("MAJ_AUTO=0 : aucune mise à jour automatique. Le planificateur s'arrête.")
        return

    arguments = arguments_maj()

    while True:
        maintenant = datetime.now(timezone.utc)
        prochain = maintenant.replace(hour=heure, minute=minute, second=0, microsecond=0)
        if prochain <= maintenant:
            prochain += timedelta(days=1)

        # Au démarrage, si l'heure du jour est déjà passée et que la mise à jour n'a pas eu lieu,
        # on la fait tout de suite : un pod redémarré en fin de journée ne saute pas son tour.
        aujourdhui = maintenant.date().isoformat()
        en_retard = (maintenant.hour, maintenant.minute) >= (heure, minute) and dernier_jour() != aujourdhui
        if en_retard:
            dire(f"mise à jour du {aujourdhui} pas encore faite : on la lance maintenant")
        else:
            attente = (prochain - maintenant).total_seconds()
            dire(f"prochaine mise à jour le {prochain:%d/%m/%Y à %H:%M} UTC "
                 f"(dans {attente / 3600:.1f} h)")
            while attente > 0:
                time.sleep(min(attente, 900))        # réveils courts : un pod tué se rattrape
                attente = (prochain - datetime.now(timezone.utc)).total_seconds()
            aujourdhui = datetime.now(timezone.utc).date().isoformat()
            if dernier_jour() == aujourdhui:
                continue

        debut = time.time()
        jour_essai = datetime.now(timezone.utc).date().isoformat()
        code, essais = essais_du_jour(lambda: appeler(*arguments), essais=essais_voulus())
        noter(jour_essai)
        dire(f"mise à jour terminée en {(time.time() - debut) / 60:.0f} min, code {code}, {essais} essai(s)")
        recalcul_hebdomadaire()
        time.sleep(60)                                # on ne repart jamais en boucle serrée


if __name__ == "__main__":
    try:
        if "--une-fois" in sys.argv[1:]:
            raise SystemExit(une_fois())
        tourner()
    except KeyboardInterrupt:
        pass
    except Exception as e:                           # noqa: BLE001
        # Le planificateur ne doit jamais emporter le serveur avec lui : le site passe avant.
        dire(f"planificateur arrêté — {type(e).__name__}: {e}")
