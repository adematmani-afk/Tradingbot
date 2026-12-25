"""Où se passe l'événement ? Continent, pays et zone maritime d'influence.

Chaque mer ou détroit est rattaché aux continents qui le bordent : un navire saisi en mer Rouge
apparaît donc à la fois en Afrique et en Asie, même si aucun pays n'est cité.
"""
import json
import os
import re
from collections import Counter
from urllib.parse import urlsplit

AF, AN, AS, EU, OC = "Afrique", "Antarctique", "Asie", "Europe", "Océanie"
NA, SA = "Amérique du Nord", "Amérique du Sud"
CONTINENTS = (AF, NA, SA, AN, AS, EU, OC)

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "geographie.json"), encoding="utf-8") as f:
    PAYS = json.load(f)["pays"]            # {code FIPS de GDELT: nom, iso, continent, population, noms}
PAYS["PG"] = {"nom": "Spratly Islands", "iso": None, "continent": AS, "population": 0, "noms": []}

# zone: (continents, noms cherchés dans les titres et les lieux ; GDELT donne les lieux en anglais)
MERS = {
    "détroit d'Ormuz et golfe Persique": ((AS,), r"hormuz|ormuz|persian gulf|arabian gulf|golfe persique|gulf of oman|"
                                                 r"golfe d['’]oman|golfo p[ée]rsico"),
    "mer Rouge et Bab el-Mandeb": ((AF, AS), r"red sea|mer rouge|mar rojo|mar vermelho|rotes meer|bab[- ]el[- ]mandeb|"
                                             r"bab al[- ]mandab|gulf of aden|golfe d['’]aden|houthis?|красн\w+ мор\w+"),
    "canal de Suez": ((AF, AS), r"suez"),
    "canal de Panama": ((NA, SA), r"panama canal|canal de panam[aá]"),
    "détroit de Malacca": ((AS,), r"malacca|singapore strait"),
    "détroit de Taïwan": ((AS,), r"taiwan strait|d[ée]troit de ta[iï]wan|bashi channel|台湾海峡|台灣海峽"),
    "mer de Chine méridionale": ((AS,), r"south china sea|west philippine sea|mer de chine m[ée]ridionale|spratly|"
                                        r"paracel|scarborough shoal|thomas shoal|南海"),
    "mer de Chine orientale et mer du Japon": ((AS,), r"east china sea|sea of japan|yellow sea|senkaku|diaoyu"),
    "mer Noire et Bosphore": ((EU, AS), r"black sea|mer noire|mar negro|schwarzes meer|bosphorus|bosporus|bosphore|"
                                        r"dardanelles|sea of azov|kerch strait|ч[её]рн\w+ мор\w+"),
    "mer Baltique": ((EU,), r"baltic sea|mer baltique|ostsee|[öo]stersj[öo]n|it[äa]mer\w*|gulf of finland|gulf of bothnia|"
                            r"estlink\w*|балтийск\w+ мор\w+"),
    "mer du Nord et Manche": ((EU,), r"north sea|mer du nord|nordsee|english channel|strait of dover"),
    "Méditerranée et Gibraltar": ((EU, AF, AS), r"mediterranean sea|m[ée]diterran[ée]e|mediterr[áa]neo|gibraltar|"
                                                r"adriatic sea|aegean sea|ionian sea"),
    "mer Caspienne": ((AS, EU), r"caspian sea|mer caspienne"),
    "golfe de Guinée": ((AF,), r"gulf of guinea|golfe de guin[ée]e"),
    "canal du Mozambique et cap de Bonne-Espérance": ((AF,), r"mozambique channel|cape of good hope|"
                                                             r"cap de bonne[- ]esp[ée]rance"),
    "Arctique": ((NA, EU, AS), r"arctic ocean|northern sea route|northwest passage|barents sea|bering (?:sea|strait)|"
                               r"kara sea|svalbard|passage du nord[- ]ouest|океан\w* арктик\w*"),
    "golfe du Mexique": ((NA,), r"gulf of (?:mexico|america)|golfe du mexique|golfo de m[ée]xico"),
    "mer des Caraïbes": ((NA, SA), r"caribbean sea|mer des cara[iï]bes|mar caribe"),
    "Grands Lacs et Saint-Laurent": ((NA,), r"st\.? lawrence seaway|voie maritime du saint[- ]laurent|great lakes shipping"),
    "Magellan et passage de Drake": ((SA, AN), r"strait of magellan|estrecho de magallanes|drake passage|pasaje de drake"),
    "océan Austral": ((AN,), r"southern ocean|oc[ée]an austral|ross sea|weddell sea"),
    "Pacifique Sud et mer de Corail": ((OC,), r"coral sea|tasman sea|torres strait|solomon sea|mer de corail"),
    "mer d'Arabie et océan Indien": ((AS, AF), r"arabian sea|indian ocean|bay of bengal|mer d['’]arabie|oc[ée]an indien"),
}
_MERS = {z: re.compile(rf"(?<!\w)(?:{m})(?!\w)", re.I) for z, (_, m) in MERS.items()}
_NOM_VERS_CODE = {n: code for code, p in PAYS.items() for n in p["noms"]}
_PAYS = re.compile(r"(?<!\w)(?:" + "|".join(sorted(map(re.escape, _NOM_VERS_CODE), key=len, reverse=True)) + r")(?!\w)",
                   re.I)


def mers(texte):
    return [z for z, m in _MERS.items() if m.search(texte)]


def pays_du_titre(titre):
    # « İran » en turc : la minuscule du İ ajoute un point combinant, qu'il faut retirer.
    noms = (m.lower().replace("\u0307", "") for m in _PAYS.findall(titre))
    return list(dict.fromkeys(_NOM_VERS_CODE[n] for n in noms if n in _NOM_VERS_CODE))


def codes_du_nom(nom):
    """« Quebec, Canada » -> [code du Canada] ; vide si le nom n'est pas un pays."""
    fin = (nom or "").rsplit(",", 1)[-1].strip().lower()
    code = _NOM_VERS_CODE.get(fin) or next((c for c, p in PAYS.items() if p["nom"].lower() == fin), None)
    return [code] if code else []


# Extensions nationales vendues comme des marques : elles ne disent rien du pays.
_EXTENSIONS_VENDUES = {"co", "tv", "io", "me", "ai", "cc", "ws", "to", "fm", "ly", "gg", "am", "im", "la", "vc", "sh", "ag", "su"}
_SITE_VERS_CODE = {p["iso"].lower(): c for c, p in PAYS.items()
                   if p["iso"] and p["noms"] and p["iso"].lower() not in _EXTENSIONS_VENDUES} | {"uk": "UK"}


def pays_du_site(url):
    code = _SITE_VERS_CODE.get((urlsplit(url).hostname or "").rsplit(".", 1)[-1])
    return [code] if code else []


def principaux(poids, part=0.5):
    """Pays au centre de l'article : ceux qui pèsent au moins la moitié du plus cité."""
    if not poids:
        return []
    haut = max(poids.values())
    return [c for c, n in Counter(poids).most_common(6) if n >= part * haut]


def continents(codes, zones=()):
    r = [PAYS[c]["continent"] for c in codes if c in PAYS]
    for z in zones:
        r += MERS[z][0]
    return list(dict.fromkeys(r))
