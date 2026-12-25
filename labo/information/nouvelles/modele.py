"""Format commun d'une nouvelle, quelle que soit sa source."""
import hashlib
import html
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

PISTAGE = re.compile(r"^(utm_|fbclid$|gclid$|mc_|at_medium$|at_campaign$|cmp$|ocid$)", re.I)


@dataclass
class Nouvelle:
    source: str                       # nom de la source dans sources.json
    titre: str
    url: str
    publie: str | None = None         # heure annoncée par la source (UTC), parfois absente ou fausse
    langue: str | None = None
    lieux: list = field(default_factory=list)       # lieux cités
    categories: dict = field(default_factory=dict)  # {categorie: force du signal, de 0 à 1}
    pays: list = field(default_factory=list)        # pays au centre de l'article (codes FIPS)
    mers: list = field(default_factory=list)        # zones maritimes citées
    matieres: list = field(default_factory=list)    # matières négociables citées
    entites: list = field(default_factory=list)     # noms propres cités au début du texte, en minuscules
    rupture: int = 0                  # 0, 10 ou 15 : l'article décrit-il un choc ?
    ton: float | None = None          # ton du texte selon GDELT (négatif = sombre)
    officiel: bool = False            # publié par l'institution elle-même
    media: str | None = None          # adresse du vrai média quand le lien passe par un agrégateur

    @property
    def domaine(self):
        hote = (urlsplit(self.media or self.url).hostname or "").lower()
        return hote[4:] if hote.startswith("www.") else hote

    @property
    def id(self):
        return hashlib.sha256(url_canonique(self.url).encode()).hexdigest()[:20]


def maintenant():
    return datetime.now(timezone.utc)


def iso(d):
    """Heure UTC à format fixe : l'ordre alphabétique est l'ordre du temps."""
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lire_iso(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def url_canonique(url):
    """Même article = même adresse : on retire le pistage, le fragment et les variantes de forme."""
    p = urlsplit(url.strip())
    hote = (p.hostname or "").lower()
    hote = hote[4:] if hote.startswith("www.") else hote
    params = sorted((k, v) for k, v in parse_qsl(p.query) if not PISTAGE.match(k))
    return urlunsplit(("https", hote, p.path.rstrip("/"), urlencode(params), ""))


def url_valide(url):
    try:
        p = urlsplit(url.strip())
        return p.scheme in ("http", "https") and bool(p.hostname)
    except ValueError:
        return False


def nettoyer(texte, longueur=400):
    """Texte simple : sans balises, sans caractères de contrôle, longueur bornée.

    Un titre vient d'Internet : c'est une donnée non fiable, jamais une instruction.
    """
    texte = html.unescape(html.unescape(texte or ""))
    texte = re.sub(r"</?[a-zA-Z][^>]*>", " ", texte)
    texte = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in texte)
    return re.sub(r"\s+", " ", texte).strip()[:longueur]
