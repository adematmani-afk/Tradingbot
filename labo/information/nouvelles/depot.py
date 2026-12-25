"""Mémoire des nouvelles (SQLite, un seul fichier non versionné).

Règle d'or : `connu_le` est l'heure où NOUS avons reçu la nouvelle. Le traitement ne doit utiliser
que cette heure, sinon un backtest « connaîtrait » une nouvelle avant de l'avoir reçue.
"""
import json
import os
import re
import sqlite3
import sys
import unicodedata
from array import array
from collections import Counter, defaultdict
from datetime import timedelta

from labo.information.nouvelles import affaires, criticite, geographie
from labo.information.nouvelles.modele import iso, lire_iso, maintenant

CHEMIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "nouvelles.sqlite")
FENETRE_H = 48          # au-delà, un titre semblable est un autre événement
TROP_COURANT = 500
RESSEMBLANCE = 0.5      # part minimale de mots communs (Jaccard)
ECART_TITRE = 10
AUTRE_PAYS = 0.8        # la même, quand les deux articles situent le fait dans des pays différents

SCHEMA = """
CREATE TABLE IF NOT EXISTS nouvelles(
  id TEXT PRIMARY KEY, evenement TEXT NOT NULL, source TEXT NOT NULL, domaine TEXT NOT NULL,
  titre TEXT NOT NULL, url TEXT NOT NULL, publie TEXT, connu_le TEXT NOT NULL, ancienne INTEGER NOT NULL,
  langue TEXT, lieux TEXT NOT NULL, categories TEXT NOT NULL, ton REAL, score INTEGER NOT NULL,
  officiel INTEGER NOT NULL, pays TEXT NOT NULL, mers TEXT NOT NULL, matieres TEXT NOT NULL, rupture INTEGER NOT NULL,
  entites TEXT NOT NULL DEFAULT '[]');
CREATE INDEX IF NOT EXISTS i_connu ON nouvelles(connu_le);
CREATE INDEX IF NOT EXISTS i_evenement ON nouvelles(evenement);
CREATE TABLE IF NOT EXISTS sources(
  nom TEXT PRIMARY KEY, dernier_essai TEXT, dernier_succes TEXT, derniere_nouveaute TEXT,
  echecs INTEGER NOT NULL DEFAULT 0, erreur TEXT, avertissement TEXT, curseur TEXT, etag TEXT, modifie TEXT);
CREATE TABLE IF NOT EXISTS trous(source TEXT NOT NULL, constate_le TEXT NOT NULL, detail TEXT NOT NULL);
"""


def mots(titre):
    """Mots importants d'un titre ; paires de caractères pour les écritures sans espaces."""
    t = unicodedata.normalize("NFKD", titre.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    r = set()
    for m in re.findall(r"\w+", t):
        if re.search(r"[\u3040-\u30ff\u3400-\u9fff\u0e00-\u0e7f]", m):
            r.update(m[i:i + 2] for i in range(len(m) - 1))
        elif len(m) > 3 or m.isdigit():
            r.add(m)
    return frozenset(r)


_NOM_DU_SITE = re.compile(r"\s+(?:[|–—-]|::|»)\s+[^|–—]{2,40}$")


def version(titre):
    """Titre sans le nom du site : cent radios qui recopient une dépêche ne font qu'une version."""
    return mots(_NOM_DU_SITE.sub("", titre)) or mots(titre)


class Regroupeur:
    """Rattache chaque titre à un événement déjà vu si les mots se ressemblent assez.

    Deux jours de nouvelles font plus de 500 000 titres : les mots sont donc gardés sous forme de numéros.
    """

    def __init__(self):
        self.numeros, self.titres, self.evenements, self.pays = {}, [], [], []
        self.par_mot = []           # numéro de mot -> positions des titres qui le contiennent

    def ajouter(self, evenement, m, pays=()):
        position = len(self.titres)
        numeros = array("I")
        for x in m:
            n = self.numeros.setdefault(x, len(self.par_mot))
            if n == len(self.par_mot):
                self.par_mot.append(array("I"))
            if len(self.par_mot[n]) <= TROP_COURANT:
                self.par_mot[n].append(position)
            numeros.append(n)
        self.titres.append(numeros)
        self.evenements.append(evenement)
        self.pays.append(sys.intern(" ".join(pays)))

    def chercher(self, m, pays=()):
        """Deux titres faits sur le même modèle (« séisme de 5,1 en X ») ne se confondent pas d'un pays à l'autre."""
        if len(m) < 4:
            return None
        connus = {self.numeros[x] for x in m if x in self.numeros}
        candidats = set()
        for n in connus:
            if len(self.par_mot[n]) <= TROP_COURANT:      # un mot trop courant ne distingue rien
                candidats.update(self.par_mot[n])
        meilleur, choix = 0, None
        for position in sorted(candidats):
            autre = self.titres[position]
            communs = sum(n in connus for n in autre)
            j = communs / (len(m) + len(autre) - communs)
            if pays and self.pays[position] and j < AUTRE_PAYS and not set(pays) & set(self.pays[position].split()):
                continue
            if j > meilleur:
                meilleur, choix = j, self.evenements[position]
        return choix if meilleur >= RESSEMBLANCE else None


class Depot:
    def __init__(self, chemin=CHEMIN):
        if chemin != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
        self.db = sqlite3.connect(chemin, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        if "entites" not in {c["name"] for c in self.db.execute("PRAGMA table_info(nouvelles)")}:   # base d'avant
            self.db.execute("ALTER TABLE nouvelles ADD COLUMN entites TEXT NOT NULL DEFAULT '[]'")

    def fermer(self):
        self.db.close()

    # --- écriture ---------------------------------------------------------------------------------
    def etat_source(self, nom):
        r = self.db.execute("SELECT * FROM sources WHERE nom=?", (nom,)).fetchone()
        return dict(r) if r else {}

    def regroupeur(self, quand):
        g = Regroupeur()
        for r in self.db.execute("SELECT evenement, titre, pays FROM nouvelles WHERE connu_le >= ?",
                                 (iso(quand - timedelta(hours=FENETRE_H)),)):
            g.ajouter(r["evenement"], mots(r["titre"]), json.loads(r["pays"]))
        return g

    def enregistrer(self, nom, recolte, quand=None, groupe=None):
        """Ajoute les nouvelles inédites et avance le curseur, d'un seul bloc : tout ou rien."""
        quand = quand or maintenant()
        t = iso(quand)
        groupe = groupe or self.regroupeur(quand)
        ajoutees = 0
        with self.db:
            for n in recolte.nouvelles:
                if self.db.execute("SELECT 1 FROM nouvelles WHERE id=?", (n.id,)).fetchone():
                    continue
                publie = n.publie if n.publie and n.publie <= iso(quand + timedelta(minutes=10)) else None
                ancienne = bool(publie and lire_iso(publie) < quand - timedelta(hours=FENETRE_H))
                m = mots(n.titre)
                evenement = (None if ancienne else groupe.chercher(m, n.pays)) or n.id
                self.db.execute(
                    "INSERT INTO nouvelles VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (n.id, evenement, n.source, n.domaine, n.titre, n.url, publie, t, ancienne, n.langue,
                     json.dumps(n.lieux, ensure_ascii=False), json.dumps(n.categories), n.ton,
                     criticite.score_article(n.categories, n.officiel, n.rupture, len(n.matieres),
                                             criticite.routine(n.titre)), n.officiel,
                     *(json.dumps(v, ensure_ascii=False) for v in (n.pays, n.mers, n.matieres)), n.rupture,
                     json.dumps(n.entites, ensure_ascii=False)))
                if not ancienne:
                    groupe.ajouter(evenement, m, n.pays)
                ajoutees += 1
            self.db.executemany("INSERT INTO trous VALUES(?,?,?)", [(nom, t, d) for d in recolte.trous])
            self.db.execute(
                """INSERT INTO sources(nom, dernier_essai, dernier_succes, derniere_nouveaute, echecs, erreur,
                                       avertissement, curseur, etag, modifie) VALUES(?,?,?,?,0,NULL,?,?,?,?)
                   ON CONFLICT(nom) DO UPDATE SET dernier_essai=excluded.dernier_essai,
                     dernier_succes=excluded.dernier_succes,
                     derniere_nouveaute=COALESCE(excluded.derniere_nouveaute, derniere_nouveaute),
                     echecs=0, erreur=NULL, avertissement=excluded.avertissement,
                     curseur=excluded.curseur, etag=excluded.etag, modifie=excluded.modifie""",
                (nom, t, t, t if ajoutees else None, recolte.avertissement, recolte.curseur,
                 recolte.etag, recolte.modifie))
        return ajoutees

    def noter_echec(self, nom, erreur, quand=None):
        with self.db:
            self.db.execute(
                """INSERT INTO sources(nom, dernier_essai, echecs, erreur) VALUES(?,?,1,?)
                   ON CONFLICT(nom) DO UPDATE SET dernier_essai=excluded.dernier_essai,
                     echecs=echecs+1, erreur=excluded.erreur""",
                (nom, iso(quand or maintenant()), str(erreur)[:300]))

    def purger(self, jours=14, quand=None):
        """Retire les événements anciens et mineurs. Un événement important est gardé en entier."""
        limite = iso((quand or maintenant()) - timedelta(days=jours))
        with self.db:
            return self.db.execute(
                """DELETE FROM nouvelles WHERE evenement IN (
                     SELECT evenement FROM nouvelles GROUP BY evenement
                     HAVING MAX(connu_le) < ? AND
                            MAX(score) + MIN(25, 5 * (COUNT(DISTINCT domaine) - 1)) < ?)""",
                (limite, criticite.SEUIL_IMPORTANT)).rowcount

    # --- lecture (contrat avec le traitement) -------------------------------------------------------
    def evenements(self, heures=24, a=None, seuil=criticite.SEUIL_CRITIQUE, lieu=None, categorie=None,
                   continent=None, mer=None, a_confirmer=False):
        """Affaires classées, telles qu'on les connaissait à l'instant `a` (maintenant par défaut).

        Une affaire racontée par moins de trois médias, sans source officielle, n'est pas confirmée : elle est
        rendue seulement avec a_confirmer=True, marquée `confirme: False`. Elle n'est jamais effacée.
        """
        a = a or maintenant()
        periode = (iso(a), iso(a - timedelta(hours=heures)))
        groupes = defaultdict(list)
        # On part d'un seuil plus bas : plusieurs événements modestes peuvent former une affaire critique.
        for r in self.db.execute(
                """SELECT * FROM nouvelles WHERE connu_le <= ? AND connu_le > ? AND ancienne=0 AND evenement IN (
                     SELECT evenement FROM nouvelles WHERE connu_le <= ? AND connu_le > ? AND ancienne=0
                     GROUP BY evenement
                     HAVING MAX(score) + MIN(25, 5 * (COUNT(DISTINCT domaine) - 1)) >= ?
                         OR (MAX(rupture) >= ? AND COUNT(DISTINCT domaine) >= ?))
                   ORDER BY connu_le, rowid""",
                (*periode, *periode, min(seuil, criticite.SEUIL_IMPORTANT), criticite.RUPTURE_NETTE,
                 criticite.MEDIAS_DIFFUSION)):
            groupes[r["evenement"]].append(r)

        sacs, noms, pays_de = {}, {}, {}
        for cle, articles in groupes.items():
            noms[cle] = [frozenset().union(*map(mots, json.loads(r["entites"]))) for r in articles]
            sacs[cle] = [mots(r["titre"]) | x for r, x in zip(articles, noms[cle])]
            pays_de[cle] = geographie.principaux(Counter(x for r in articles for x in json.loads(r["pays"])))
        rang = {cle: (max(r["score"] for r in articles), len({r["domaine"] for r in articles}))
                for cle, articles in groupes.items()}
        sortie = []
        for membres in affaires.reunir(sorted(groupes, key=lambda c: (*rang[c], c), reverse=True), sacs, noms,
                                       pays_de):
            articles = sorted((r for c in membres for r in groupes[c]), key=lambda r: r["connu_le"])
            e = self._resumer(membres, articles)
            if e["score"] < seuil or not (e["confirme"] or a_confirmer) or (categorie and categorie not in e["categories"]) \
                    or (continent and continent not in e["continents"]) or (mer and mer not in e["mers"]) \
                    or (lieu and not any(lieu.lower() in x.lower() for x in e["lieux"])):
                continue
            e["lieux"] = e["lieux"][:10]
            sortie.append(e)
        return sorted(sortie, key=lambda e: (e["score"], e["versions"], e["derniere_mention"]), reverse=True)

    @staticmethod
    def _resumer(membres, articles):
        meilleur = max(r["score"] for r in articles)
        diffusion = Counter(r["evenement"] for r in articles)
        # Le titre montré : parmi les mieux notés, celui de la version la plus reprise, pas un angle isolé.
        tete = max((r for r in articles if r["score"] >= meilleur - ECART_TITRE),
                   key=lambda r: (diffusion[r["evenement"]], r["score"]))
        medias = sorted({r["domaine"] for r in articles})
        versions = min(len({version(r["titre"]) for r in articles}), len(medias))
        officiel = any(r["officiel"] for r in articles)
        categories = criticite.fusionner(*(json.loads(r["categories"]) for r in articles))
        categories = sorted(categories, key=lambda c: categories[c] * criticite.CATEGORIES[c][0], reverse=True)
        pays = geographie.principaux(Counter(x for r in articles for x in json.loads(r["pays"])))
        mers = list(dict.fromkeys(x for r in articles for x in json.loads(r["mers"])))
        matieres = [m for m, _ in Counter(x for r in articles for x in json.loads(r["matieres"])).most_common(3)]
        return {
            "evenement": membres[0], "membres": membres,
            "score": criticite.score_evenement(meilleur, versions, max(r["rupture"] for r in articles)),
            "titre": tete["titre"], "url": tete["url"], "langue": tete["langue"],
            "langues": sorted({r["langue"] for r in articles if r["langue"]}),
            "categories": categories, "continents": geographie.continents(pays, mers), "mers": mers,
            "pays": [geographie.PAYS[p]["nom"] for p in pays],
            "lieux": list(dict.fromkeys(x for r in articles for x in json.loads(r["lieux"]))),
            "matieres": matieres, "actifs": criticite.actifs(matieres, categories, pays),
            "medias": medias, "versions": versions, "officiel": officiel,
            "confirme": officiel or versions >= criticite.VERSIONS_CONFIRMEES, "publie": tete["publie"],
            "connu_le": articles[0]["connu_le"], "derniere_mention": articles[-1]["connu_le"]}

    def couverture(self, heures=24, a=None, population_min=1_000_000):
        """Par continent : volume reçu, et pays peuplés dont rien n'est arrivé. Un vide est à combler, pas à croire."""
        a = a or maintenant()
        r = {c: {"articles": 0, "medias": set(), "pays": Counter()} for c in geographie.CONTINENTS}
        for x in self.db.execute("SELECT pays, domaine FROM nouvelles WHERE connu_le <= ? AND connu_le > ? AND ancienne=0",
                                 (iso(a), iso(a - timedelta(hours=heures)))):
            codes = json.loads(x["pays"])
            for c in geographie.continents(codes):
                r[c]["articles"] += 1
                r[c]["medias"].add(x["domaine"])
            for p in codes:
                r[geographie.PAYS[p]["continent"]]["pays"][p] += 1
        for c, v in r.items():
            attendus = [p for p, d in geographie.PAYS.items() if d["continent"] == c and d["population"] >= population_min]
            v["medias"], v["muets"] = len(v["medias"]), sorted(
                {geographie.PAYS[p]["nom"] for p in attendus if not v["pays"][p]})
            v["pays"] = len(v["pays"])
        return r

    def sante(self, catalogue, quand=None):
        """État de chaque source. Le silence d'une source n'est pas une absence de nouvelles."""
        quand = quand or maintenant()
        r = []
        for s in catalogue:
            e = self.etat_source(s["nom"])
            trous = self.db.execute("SELECT detail FROM trous WHERE source=? AND constate_le > ?",
                                    (s["nom"], iso(quand - timedelta(days=7)))).fetchall()
            silence = timedelta(hours=s.get("silence_h", 24))
            if not e:
                etat, detail = "jamais lue", ""
            elif e["echecs"]:
                etat, detail = "en panne", f"{e['echecs']} échec(s) de suite : {e['erreur']}"
            elif e["derniere_nouveaute"] is None or lire_iso(e["derniere_nouveaute"]) < quand - silence:
                etat, detail = "silencieuse", f"rien de neuf depuis {e['derniere_nouveaute'] or 'le début'}"
            elif e["avertissement"]:
                etat, detail = "incomplète", e["avertissement"]
            elif trous:
                etat, detail = "ok, avec trous", f"{len(trous)} en 7 jours, dernier : {trous[-1]['detail']}"
            else:
                etat, detail = "ok", ""
            r.append({"nom": s["nom"], "etat": etat, "detail": detail, "dernier_succes": e.get("dernier_succes")})
        return r
