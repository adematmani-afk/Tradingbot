"""Lecture des sources : GDELT (monde entier), flux RSS/Atom, nouvelles Yahoo.

Chaque lecteur rend une Recolte. Il lève une exception si la source est en panne :
une panne doit se voir, jamais passer pour « aucune nouvelle ».
"""
import io
import json
import os
import re
import threading
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import requests
from defusedxml import ElementTree

from labo.information.nouvelles import criticite, geographie
from labo.information.nouvelles.modele import Nouvelle, iso, nettoyer, url_valide

CATALOGUE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources.json")
AGENT = "Mozilla/5.0 (compatible; labo-information/1.0)"
TAILLE_MAX = 60_000_000          # octets, téléchargement
TAILLE_MAX_ZIP = 400_000_000     # octets, après décompression


PAUSE = "pause demandée par Google"


class SourceEnPanne(Exception):
    pass


@dataclass
class Recolte:
    nouvelles: list = field(default_factory=list)
    curseur: str | None = None       # où reprendre au prochain passage
    etag: str | None = None
    modifie: str | None = None
    avertissement: str | None = None
    trous: list = field(default_factory=list)   # périodes perdues pour de bon


def charger_catalogue(chemin=CATALOGUE):
    with open(chemin, encoding="utf-8") as f:
        sources = [s for s in json.load(f)["sources"] if s.get("actif", True)]
    noms = [s["nom"] for s in sources]
    if len(noms) != len(set(noms)):
        raise ValueError("deux sources portent le même nom dans sources.json")
    return sources


def telecharger(url, entetes=None, params=None):
    with requests.get(url, params=params, headers={"User-Agent": AGENT, **(entetes or {})},
                      timeout=(10, 60), stream=True) as r:
        if r.status_code == 304:
            return r, b""
        if r.status_code != 200:
            raise SourceEnPanne(f"HTTP {r.status_code}")
        morceaux, total = [], 0
        for m in r.iter_content(65536):
            total += len(m)
            if total > TAILLE_MAX:
                raise SourceEnPanne("réponse trop volumineuse")
            morceaux.append(m)
        return r, b"".join(morceaux)


# --- Flux RSS et Atom ---------------------------------------------------------------------------

def _nom(e):
    return e.tag.rsplit("}", 1)[-1].lower() if isinstance(e.tag, str) else ""


def lire_date(texte):
    """Heure UTC, ou None. Sans fuseau annoncé, on suppose UTC."""
    if not texte:
        return None
    texte = texte.strip()
    for lire in (parsedate_to_datetime, lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))):
        try:
            d = lire(texte)
            return iso(d if d.tzinfo else d.replace(tzinfo=timezone.utc))
        except (ValueError, TypeError, IndexError, OverflowError):
            pass
    return None


def _suspension(item, source):
    """Suspension de cotation Nasdaq : l'élément n'a pas de lien, et sa date est celle du jour seulement."""
    x = {_nom(e): nettoyer(e.text) for e in item}
    symbole, jour, heure = (x.get(k, "") for k in ("issuesymbol", "haltdate", "halttime"))
    if not (symbole and jour and heure):
        return None, None, None
    titre = f"Suspension de cotation : {symbole} ({x.get('issuename', '')}), motif {x.get('reasoncode') or 'inconnu'}"
    lien = source["page"] + "&" + urlencode({"symbole": symbole, "debut": f"{jour} {heure}"})
    try:
        d = datetime.strptime(f"{jour} {heure[:8]}", "%m/%d/%Y %H:%M:%S").replace(tzinfo=ZoneInfo("America/New_York"))
    except ValueError:
        return titre, lien, None
    return titre, lien, iso(d)


def analyser_flux(contenu, source):
    try:
        racine = ElementTree.fromstring(contenu)
    except Exception as e:
        raise SourceEnPanne(f"flux illisible ({type(e).__name__})") from e
    if _nom(racine) not in ("rss", "feed", "rdf"):
        raise SourceEnPanne(f"ce n'est pas un flux RSS (<{_nom(racine)}>)")
    nouvelles, vus = [], 0
    for item in (e for e in racine.iter() if _nom(e) in ("item", "entry")):
        vus += 1
        titre = lien = date = media = None
        resume = ""
        for e in item:
            n = _nom(e)
            if n == "title" and not titre:
                titre = nettoyer("".join(e.itertext()))
            elif n == "link" and e.get("rel", "alternate") == "alternate" and not lien:
                lien = (e.get("href") or e.text or "").strip()
            elif n in ("pubdate", "published", "date", "updated") and (date is None or n != "updated"):
                date = lire_date(e.text) or date
            elif n == "source" and url_valide(e.get("url") or ""):
                media = e.get("url")
            elif n in ("summary", "description") and source.get("resume"):
                resume = nettoyer("".join(e.itertext()), 2000)
        if source.get("suspensions"):
            titre, lien, date = _suspension(item, source)
        if not titre or not lien or not url_valide(lien):
            continue
        # Le nom de l'institution figure dans tous ses titres : il ne dit rien du sujet.
        texte = re.sub(source["ignorer"], " ", f"{titre} {resume}", flags=re.I) if source.get("ignorer") \
            else f"{titre} {resume}"
        mineur = bool(source.get("mineur") and re.search(source["mineur"], titre, re.I))
        fixes = {c: 1.0 for c in source.get("categories", [])}
        nouvelles.append(Nouvelle(
            source=source["nom"], titre=titre, url=lien, publie=date, langue=source.get("langue"),
            lieux=[source["pays"]] if source.get("pays") else [],
            categories={} if mineur else criticite.fusionner(fixes, criticite.par_titre(texte)),
            officiel=source.get("officiel", False), media=media,
            pays=(geographie.pays_du_titre(titre) or geographie.codes_du_nom(source.get("pays"))
                  or geographie.pays_du_site(media or lien)),
            mers=geographie.mers(texte), matieres=criticite.matieres(texte),
            rupture=0 if mineur else max(source.get("rupture", 0), criticite.rupture(texte))))
    if vus and not nouvelles:
        raise SourceEnPanne(f"{vus} élément(s) reçu(s), aucun lisible : le format a changé")
    return nouvelles


def lire_flux(source, etat):
    entetes = {}
    if etat.get("etag"):
        entetes["If-None-Match"] = etat["etag"]
    if etat.get("modifie"):
        entetes["If-Modified-Since"] = etat["modifie"]
    if source.get("contact"):
        # La SEC exige que tout programme donne une adresse de contact.
        contact = os.environ.get("INFO_CONTACT", "").strip()
        if not contact:
            raise SourceEnPanne("à configurer : définir INFO_CONTACT (adresse courriel de contact)")
        entetes["User-Agent"] = f"labo-information/1.0 ({contact})"
    demander = _GOOGLE.demander if urlsplit(source["url"]).hostname == "news.google.com" else telecharger
    r, contenu = demander(source["url"], entetes=entetes)
    if r.status_code == 304:
        return Recolte(etag=etat.get("etag"), modifie=etat.get("modifie"))
    return Recolte(analyser_flux(contenu, source), etag=r.headers.get("ETag"),
                   modifie=r.headers.get("Last-Modified"))


# --- GDELT ----------------------------------------------------------------------------------------
# Un fichier toutes les 15 minutes, nommé par son heure : on peut donc rattraper un arrêt.
# Colonnes GKG 2.1 : 3 domaine, 4 adresse, 8 thèmes, 10 lieux, 12 personnes, 14 organisations, 23 noms propres
# (tous avec position), 15 ton, 25 langue, 26 extras. Thèmes, lieux et noms sont en anglais, même pour les traductions.

GDELT = "https://storage.googleapis.com/data.gdeltproject.org/gdeltv2/"
PAS = timedelta(minutes=15)
FORMAT = "%Y%m%d%H%M%S"
EN_TETE = 350                    # caractères : un thème cité là est sans doute le sujet de l'article
NOMS_EN_TETE = 700               # les noms propres du début disent de quel fait on parle
_TITRE = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", re.S)


def _entites(x):
    """Villes, personnes et organisations du début de l'article : le lien entre deux langues."""
    r = {}
    for bloc in x[10].split(";"):
        b = bloc.split("#")
        if len(b) >= 9 and b[0] in ("3", "4") and b[-1].isdigit() and int(b[-1]) < NOMS_EN_TETE:
            r[b[1].split(",")[0].lower()] = None
    for colonne in (x[12], x[14], x[23]):
        for bloc in colonne.split(";"):
            nom, _, position = bloc.rpartition(",")
            if nom and position.isdigit() and int(position) < NOMS_EN_TETE:
                r[nom.lower()] = None
    return [nettoyer(n, 60) for n in list(r)[:20]]


def analyser_gkg(texte, source):
    nouvelles = []
    for ligne in texte.split("\n"):
        x = ligne.rstrip("\r").split("\t")
        if len(x) < 27 or not url_valide(x[4]):
            continue
        m = _TITRE.search(x[26])
        titre = nettoyer(m.group(1)) if m else ""
        if not titre:
            continue
        themes = Counter()
        for bloc in x[8].split(";"):
            code, _, position = bloc.rpartition(",")
            if code and position.isdigit() and int(position) < EN_TETE:
                themes[code] += 1
        lieux, pays = Counter(), Counter()
        for bloc in x[10].split(";"):
            b = bloc.split("#")
            if len(b) >= 9 and b[1]:
                poids = 3 if b[-1].isdigit() and int(b[-1]) < EN_TETE else 1    # le lieu du début compte plus
                lieux[b[1]] += poids
                if b[2] in geographie.PAYS:
                    pays[b[2]] += poids
        lieux = [nettoyer(lieu, 100) for lieu, _ in lieux.most_common(15)]
        for code in geographie.pays_du_titre(titre):
            pays[code] += 3
        if not pays:    # un journal local ne nomme pas toujours son pays : l'adresse du site le donne
            pays.update(geographie.pays_du_site(x[4]))
        langue = re.search(r"srclc:(\w+)", x[25])
        try:
            ton = round(float(x[15].split(",")[0]), 2)
        except ValueError:
            ton = None
        nouvelles.append(Nouvelle(
            source=source["nom"], titre=titre, url=x[4], langue=langue.group(1) if langue else "eng",
            lieux=lieux, pays=geographie.principaux(pays), ton=ton, entites=_entites(x),
            mers=geographie.mers(" ; ".join([titre, *lieux[:5]])),
            matieres=criticite.matieres(titre, themes), rupture=criticite.rupture(titre, themes),
            categories=criticite.par_article(titre, themes, langue.group(1) if langue else "eng")))
    return nouvelles


def _dezipper(contenu):
    try:
        with zipfile.ZipFile(io.BytesIO(contenu)) as z:
            info = z.infolist()[0]
            if info.file_size > TAILLE_MAX_ZIP:
                raise SourceEnPanne("archive trop volumineuse")
            return z.read(info).decode("utf-8", "replace")
    except (zipfile.BadZipFile, IndexError) as e:
        raise SourceEnPanne("archive GDELT illisible") from e


def lire_gdelt(source, etat):
    traduit = source.get("traduit", False)
    suffixe = ".translation.gkg.csv.zip" if traduit else ".gkg.csv.zip"
    _, index = telecharger(GDELT + ("lastupdate-translation.txt" if traduit else "lastupdate.txt"))
    trouve = re.search(r"/(\d{14})" + re.escape(suffixe), index.decode("utf-8", "replace"))
    if not trouve:
        raise SourceEnPanne("index GDELT inattendu")
    dernier = datetime.strptime(trouve.group(1), FORMAT)
    r = Recolte(curseur=etat.get("curseur"))
    if etat.get("curseur"):
        debut = datetime.strptime(etat["curseur"], FORMAT) + PAS
        limite = dernier - timedelta(hours=source.get("rattrapage_h", 6))
        if debut < limite:
            r.trous.append(f"{debut} à {limite - PAS} UTC : arrêt trop long pour être rattrapé")
            debut = limite
    else:
        debut = dernier

    lots = 0
    while debut <= dernier and lots < source.get("lots_max", 4):
        nom = debut.strftime(FORMAT)
        try:
            _, contenu = telecharger(GDELT + nom + suffixe)
        except SourceEnPanne as e:
            # Un lot ancien absent ne reviendra pas ; le dernier annoncé, lui, sera retenté.
            if str(e) != "HTTP 404" or debut == dernier:
                if not r.nouvelles:
                    raise
                r.avertissement = f"lot {nom} : {e}"
                break
            r.trous.append(f"{debut} UTC : lot absent chez GDELT")
        else:
            r.nouvelles += analyser_gkg(_dezipper(contenu), source)
        r.curseur = nom
        debut += PAS
        lots += 1
    return r


# --- Yahoo ------------------------------------------------------------------------------------------

def lire_yahoo(source, etat):
    vues, echecs = {}, []
    for q in source["recherches"]:
        try:
            _, contenu = telecharger("https://query1.finance.yahoo.com/v1/finance/search",
                                     params={"q": q, "newsCount": 20, "quotesCount": 0})
            articles = json.loads(contenu).get("news", [])
        except (SourceEnPanne, requests.RequestException, ValueError) as e:
            echecs.append(f"{q} : {e}")
            continue
        for a in articles:
            titre, url = nettoyer(a.get("title")), a.get("link") or ""
            if titre and url_valide(url):
                publie = a.get("providerPublishTime")
                vues[url] = Nouvelle(
                    source=source["nom"], titre=titre, url=url, langue="en",
                    publie=iso(datetime.fromtimestamp(publie, timezone.utc)) if publie else None,
                    categories=criticite.par_titre(titre), rupture=criticite.rupture(titre),
                    matieres=criticite.matieres(titre), pays=geographie.pays_du_titre(titre),
                    mers=geographie.mers(titre))
    if len(echecs) == len(source["recherches"]):
        raise SourceEnPanne(echecs[0])
    return Recolte(list(vues.values()), avertissement=" ; ".join(echecs) or None)


# --- Google Actualités, pays par pays ----------------------------------------------------------------
# Complète GDELT dans les pays peu couverts : une recherche par pays, dans une langue qu'on y parle.

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vocabulaire.json"), encoding="utf-8") as _f:
    VOCABULAIRE = json.load(_f)["langues"]


class _Rythme:
    """Toutes les recherches Google passent ici, une à la fois, à un rythme qui s'adapte.

    Google ne publie pas sa limite. Après un refus (HTTP 429), on se tait quinze minutes, puis on va deux fois
    moins vite ; chaque succès accélère un peu. Une source qui devrait trop attendre rend la main : elle ne doit
    pas retarder les autres.
    """
    ECART_MIN_S, ECART_MAX_S, ATTENTE_MAX_S, PAUSE_S = 5, 300, 12, 900

    def __init__(self):
        self.verrou, self.ecart, self.libre = threading.Lock(), self.ECART_MIN_S, 0

    def demander(self, url, **k):
        with self.verrou:
            attente = self.libre - time.monotonic()
            if attente > self.ATTENTE_MAX_S:
                raise SourceEnPanne(f"{PAUSE}, encore {attente:.0f} s")
            time.sleep(max(0, attente))
            try:
                r = telecharger(url, **k)
            except SourceEnPanne as e:
                if "429" in str(e) or "503" in str(e):
                    self.ecart = min(self.ECART_MAX_S, 2 * self.ecart)
                    self.libre = time.monotonic() + self.PAUSE_S
                raise
            self.ecart = max(self.ECART_MIN_S, 0.97 * self.ecart)
            self.libre = time.monotonic() + self.ecart
            return r


_GOOGLE = _Rythme()


def _chercher_google(requete, langue, source):
    v = VOCABULAIRE[langue]
    _, contenu = _GOOGLE.demander("https://news.google.com/rss/search", params={
        "q": requete, "hl": v["hl"], "gl": v["gl"], "ceid": v["ceid"]})
    return analyser_flux(contenu, {"nom": source["nom"], "langue": langue})


def _tournee(source, etat, travaux, lire_un, nommer=str):
    """Fait `lot` recherches, puis reprend à la suivante au prochain passage."""
    depart = int(etat.get("curseur") or 0) % len(travaux)
    lot = [travaux[(depart + k) % len(travaux)] for k in range(min(source["lot"], len(travaux)))]
    r, echecs, faits = Recolte(), [], 0
    for travail in lot:
        try:
            r.nouvelles += lire_un(travail)
        except (SourceEnPanne, requests.RequestException) as e:
            echecs.append(f"{nommer(travail)} : {e}")
            if PAUSE in str(e) or "429" in str(e) or "503" in str(e):
                break           # on reprendra à cette recherche-ci
        faits += 1
    if echecs and not r.nouvelles:
        raise SourceEnPanne(echecs[0])
    r.curseur = str((depart + faits) % len(travaux))
    r.avertissement = " ; ".join(echecs)[:300] or None
    return r


def lire_google(source, etat):
    """Pays du continent, chacun dans une langue qu'on y parle."""
    codes = sorted(c for c, p in geographie.PAYS.items() if p["continent"] == source["continent"] and p.get("recherche"))

    def lire_un(code):
        langue, nom = geographie.PAYS[code]["recherche"]
        trouvees = _chercher_google(f'"{nom}" ({VOCABULAIRE[langue]["mots"]}) when:1d', langue, source)
        for n in trouvees:
            # Le pays cherché ne vaut que faute de mieux : une mer citée situe mieux l'événement.
            n.pays = geographie.pays_du_titre(n.titre) or ([] if n.mers else [code])
        return trouvees

    return _tournee(source, etat, codes, lire_un, lambda code: geographie.PAYS[code]["nom"])


def lire_chocs(source, etat):
    """Nouvelles de la dernière heure, dans treize langues : c'est notre voie la plus rapide sans compte."""
    travaux = [(langue, i) for i in range(2) for langue in VOCABULAIRE]
    return _tournee(source, etat, travaux, lambda t: _chercher_google(
        f"({VOCABULAIRE[t[0]]['chocs'][t[1]]}) when:1h", t[0], source), lambda t: f"{t[0]} {t[1] + 1}")


def lire_medias(source, etat):
    """Titres de médias qui refusent les programmes sur leur site, tels que Google Actualités les publie."""
    return _tournee(source, etat, source["sites"], lambda site: _chercher_google(
        f"site:{site} when:{source.get('depuis', '1d')}", source.get("langue", "en"), source))


LECTEURS = {"rss": lire_flux, "gdelt": lire_gdelt, "yahoo": lire_yahoo, "google": lire_google,
            "chocs": lire_chocs, "medias": lire_medias}


def lire(source, etat):
    return LECTEURS[source["type"]](source, etat)
