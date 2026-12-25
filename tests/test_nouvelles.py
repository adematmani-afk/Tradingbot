"""Département Information, nouvelles. Aucun accès au réseau : les sources sont simulées."""
import io
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from labo.information.nouvelles import criticite, epreuve, geographie, sources, veille
from labo.information.nouvelles.depot import Depot
from labo.information.nouvelles.modele import Nouvelle, iso, nettoyer, url_canonique
from labo.information.nouvelles.sources import Recolte, SourceEnPanne

T0 = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def nouvelle(titre, url, **k):
    k.setdefault("categories", criticite.par_titre(titre))
    return Nouvelle("test", titre, url, **k)


@pytest.fixture
def depot():
    d = Depot(":memory:")
    yield d
    d.fermer()


def test_catalogue_valide():
    for s in sources.charger_catalogue():
        assert s["type"] in sources.LECTEURS and s["minutes"] > 0
        assert s["type"] != "rss" or s["url"].startswith("https://")
        assert set(s.get("categories", [])) <= set(criticite.CATEGORIES)


def test_url_canonique():
    a = url_canonique("http://www.Site.com/a/?utm_source=x&b=2&a=1#haut")
    assert a == url_canonique("https://site.com/a?a=1&b=2")
    assert a != url_canonique("https://site.com/a?a=1&b=3")


def test_nettoyer_titre_hostile():
    assert nettoyer("<b>Pétrole</b> &amp;amp; gaz\x1b[31m\n\u202e fin") == "Pétrole & gaz [31m fin"
    assert nettoyer("Hausse < 5 % et > 2 %") == "Hausse < 5 % et > 2 %"


@pytest.mark.parametrize("titre,categorie", [
    ("Bank of Canada holds key rate", "politique_monetaire"),
    ("La Banque du Canada baisse son taux directeur", "politique_monetaire"),
    ("Trump imposes 100% tariff on coal", "commerce_sanctions"),
    ("Panne d’électricité majeure à Montréal", "energie"),
    ("Séisme de magnitude 7 au Japon", "catastrophe"),
])
def test_categories_du_titre(titre, categorie):
    assert categorie in criticite.par_titre(titre)


def test_mots_entiers_seulement():
    assert criticite.par_titre("Le festival de Bcely et ses hackberries") == {}


def test_themes_et_scores():
    assert criticite.par_themes({"SANCTIONS": 1}) == {"commerce_sanctions": 0.5}
    assert criticite.par_themes({"SANCTIONS": 3}) == {"commerce_sanctions": 0.85}
    assert criticite.score_article({}) == 0
    assert criticite.score_article({"macro": 1.0}, officiel=True) == 65
    assert criticite.score_evenement(50, 4) == 60
    assert criticite.score_evenement(50, 100) == 75
    assert criticite.score_evenement(0, 14, force_rupture=15) == 0
    assert criticite.score_evenement(0, 15, force_rupture=10) == 0
    assert criticite.score_evenement(0, 15, force_rupture=15) == criticite.SEUIL_CRITIQUE


RSS = """<?xml version="1.0"?><rss><channel><title>Fil</title>
<item><title><![CDATA[Fed cuts interest rates]]></title><link>https://ex.com/1</link>
<pubDate>Thu, 24 Dec 2026 07:00:00 -0500</pubDate></item>
<item><title>Lien dangereux</title><link>javascript:alert(1)</link></item></channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>8-K - X INC</title>
<link rel="alternate" href="https://ex.com/2"/><updated>2026-12-24T12:00:00Z</updated>
<summary>Item 1.03: Bankruptcy or Receivership</summary></entry></feed>"""


def test_flux_rss_et_atom():
    r = sources.analyser_flux(RSS, {"nom": "fed", "pays": "United States", "officiel": True})
    assert len(r) == 1 and r[0].publie == "2026-12-24T12:00:00Z" and r[0].officiel
    assert r[0].lieux == ["United States"] and "politique_monetaire" in r[0].categories
    a = sources.analyser_flux(ATOM, {"nom": "sec", "resume": True})
    assert a[0].url == "https://ex.com/2" and "entreprise" in a[0].categories


def test_nom_de_l_institution_et_alertes_mineures():
    def cat(titre, **k):
        x = f"<rss><item><title>{titre}</title><link>https://ex.com/1</link></item></rss>"
        return sources.analyser_flux(x, {"nom": "x", **k})[0].categories

    assert cat("Bank of Canada unveils new bank note", ignorer="bank of canada") == {}
    assert "politique_monetaire" in cat("Bank of Canada raises the policy rate", ignorer="bank of canada")
    assert cat("Green earthquake alert", mineur="^green") == {}


def test_suspension_nasdaq():
    x = """<rss xmlns:n="http://www.nasdaqtrader.com/"><item><title>ABC</title><n:HaltDate>12/24/2026</n:HaltDate>
    <n:HaltTime>09:50:00.000</n:HaltTime><n:IssueSymbol>ABC</n:IssueSymbol><n:IssueName>Abc Inc</n:IssueName>
    <n:ReasonCode>T1</n:ReasonCode></item></rss>"""
    s = {"nom": "n", "suspensions": True, "page": "https://ex.com/?id=1"}
    n = sources.analyser_flux(x, s)[0]
    assert "ABC (Abc Inc), motif T1" in n.titre and n.publie == "2026-12-24T14:50:00Z"


def test_flux_au_format_change_est_une_panne():
    with pytest.raises(SourceEnPanne, match="aucun lisible"):
        sources.analyser_flux("<rss><item><title>Sans lien</title></item></rss>", {"nom": "x"})


def test_agregateur_credite_le_vrai_media():
    x = """<rss><item><title>T</title><link>https://news.google.com/a</link>
    <source url="https://www.ledevoir.com">Le Devoir</source></item></rss>"""
    assert sources.analyser_flux(x, {"nom": "g"})[0].domaine == "ledevoir.com"


def test_sec_exige_un_contact(monkeypatch):
    monkeypatch.delenv("INFO_CONTACT", raising=False)
    with pytest.raises(SourceEnPanne, match="INFO_CONTACT"):
        sources.lire_flux({"nom": "sec", "url": "https://x", "contact": True}, {})


@pytest.mark.parametrize("contenu", [
    "<html><body>Accès refusé</body></html>", "pas du xml",
    '<!DOCTYPE x [<!ENTITY a "b">]><rss><channel><item><title>&a;</title></item></channel></rss>'])
def test_flux_illisible_est_une_panne(contenu):
    with pytest.raises(SourceEnPanne):
        sources.analyser_flux(contenu, {"nom": "x"})


def ligne_gkg(url="https://journal.qc.ca/a", titre="Gr&#xE8;ve au port"):
    x = [""] * 27
    x[3], x[4] = "journal.qc.ca", url
    x[8] = "SANCTIONS,20;SANCTIONS,90;CYBER_ATTACK,3000"
    x[10] = "4#Montreal, Quebec, Canada#CA#CA10##45.5#-73.5#1#40;1#Canada#CA#CA##60#-96#CA#90;1#France#FR#FR##46#2#FR#2900"
    x[15], x[25] = "-2.561,1,2", "srclc:fra;eng:GT-FRA 1.0"
    x[26] = f"<PAGE_TITLE>{titre}</PAGE_TITLE>"
    return "\t".join(x)


def test_gkg():
    r = sources.analyser_gkg(ligne_gkg() + "\nligne\tcassée\n", {"nom": "g"})
    assert len(r) == 1
    n = r[0]
    assert (n.titre, n.langue, n.ton) == ("Grève au port", "fra", -2.56)
    assert n.lieux == ["Montreal, Quebec, Canada", "Canada", "France"] and n.pays == ["CA"]
    assert n.categories["commerce_sanctions"] == 0.85 and "social" in n.categories
    assert "cyber" not in n.categories                       # le thème cité au loin est ignoré


def faux_gdelt(monkeypatch, dernier, absents=()):
    demandes = []

    def telecharger(url, *a, **k):
        if url.endswith("lastupdate.txt"):
            return None, f"1 abc http://data.gdeltproject.org/gdeltv2/{dernier}.gkg.csv.zip".encode()
        nom = url.rsplit("/", 1)[1][:14]
        demandes.append(nom)
        if nom in absents:
            raise SourceEnPanne("HTTP 404")
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("x.csv", ligne_gkg(f"https://j.ca/{nom}"))
        return None, b.getvalue()

    monkeypatch.setattr(sources, "telecharger", telecharger)
    return demandes


def test_gdelt_rattrape_un_arret(monkeypatch):
    demandes = faux_gdelt(monkeypatch, "20261224120000", absents=["20261224113000"])
    r = sources.lire_gdelt({"nom": "g"}, {"curseur": "20261224110000"})
    assert demandes == ["20261224111500", "20261224113000", "20261224114500", "20261224120000"]
    assert r.curseur == "20261224120000" and len(r.nouvelles) == 3 and len(r.trous) == 1


def test_gdelt_arret_trop_long_laisse_une_trace(monkeypatch, depot):
    faux_gdelt(monkeypatch, "20261224120000")
    r = sources.lire_gdelt({"nom": "g", "rattrapage_h": 1, "lots_max": 2}, {"curseur": "20261223120000"})
    assert r.curseur == "20261224111500" and len(r.trous) == 1
    depot.enregistrer("g", r, T0)
    depot.enregistrer("g", Recolte([nouvelle("Autre", "https://j.ca/z")], curseur=r.curseur), T0)
    assert depot.sante([{"nom": "g"}], T0)[0]["etat"] == "ok, avec trous"


def test_gdelt_dernier_lot_absent_sera_retente(monkeypatch):
    faux_gdelt(monkeypatch, "20261224120000", absents=["20261224120000"])
    with pytest.raises(SourceEnPanne):
        sources.lire_gdelt({"nom": "g"}, {"curseur": "20261224114500"})


def test_dedoublonnage_et_regroupement(depot):
    a = nouvelle("Trump imposes sweeping tariff on imported steel", "https://a.com/1")
    b = nouvelle("Trump imposes sweeping tariff on imported steel - Radio B", "https://b.com/1")
    c = nouvelle("Hockey: Montreal wins against Toronto tonight", "https://c.com/1")
    assert depot.enregistrer("test", Recolte([a, b, c, a]), T0) == 3
    assert depot.enregistrer("test", Recolte([a]), T0) == 0
    ev = depot.evenements(a=T0, seuil=55, a_confirmer=True)
    assert len(ev) == 1 and ev[0]["medias"] == ["a.com", "b.com"] and ev[0]["versions"] == 1


def test_regroupement_en_chinois(depot):
    depot.enregistrer("t", Recolte([
        nouvelle("中国人民银行宣布下调利率", "https://a.cn/1", categories={"politique_monetaire": 1.0}),
        nouvelle("中国人民银行宣布下调利率了", "https://b.cn/1", categories={"politique_monetaire": 1.0})]), T0)
    assert len(depot.evenements(a=T0, seuil=55, a_confirmer=True)) == 1


def test_aucune_fuite_du_futur(depot):
    """A l'instant T, ni les articles reçus après T, ni leur effet sur le score ne sont visibles."""
    titre = "Oil prices surge after pipeline explosion overseas"
    depot.enregistrer("t", Recolte([nouvelle(titre, "https://a.com/1", publie=iso(T0))]), T0 + timedelta(hours=1))
    depot.enregistrer("t", Recolte([nouvelle(titre, "https://b.com/1")]), T0 + timedelta(hours=3))
    assert depot.evenements(a=T0, seuil=0, a_confirmer=True) == []
    assert len(depot.evenements(a=T0 + timedelta(hours=2), seuil=0, a_confirmer=True)[0]["medias"]) == 1
    assert len(depot.evenements(a=T0 + timedelta(hours=4), seuil=0, a_confirmer=True)[0]["medias"]) == 2


def test_vieille_nouvelle_et_date_future(depot):
    depot.enregistrer("t", Recolte([
        nouvelle("Bank run in progress somewhere", "https://a.com/1", publie=iso(T0 - timedelta(days=30))),
        nouvelle("Market crash reported everywhere", "https://a.com/2", publie=iso(T0 + timedelta(days=2)))]), T0)
    ev = depot.evenements(a=T0, seuil=55, a_confirmer=True)
    assert [e["url"] for e in ev] == ["https://a.com/2"] and ev[0]["publie"] is None


def test_filtres(depot):
    depot.enregistrer("t", Recolte([
        nouvelle("Bank failure shakes markets", "https://a.com/1", lieux=["Quebec, Canada"])]), T0)
    def n(**k):
        return len(depot.evenements(a=T0, seuil=55, a_confirmer=True, **k))

    assert n(lieu="quebec") and not n(lieu="Japan")
    assert n(categorie="crise_financiere") and not n(categorie="cyber")


def test_purge_garde_le_critique(depot):
    depot.enregistrer("t", Recolte([nouvelle("Bank failure shakes markets", "https://a.com/1"),
                                    nouvelle("Concert de Noël au village", "https://a.com/2")]), T0)
    assert depot.purger(quand=T0 + timedelta(days=5)) == 0
    assert depot.purger(quand=T0 + timedelta(days=20)) == 1


def test_une_panne_n_arrete_pas_les_autres_et_se_voit(depot):
    def lecteur(s, etat):
        if s["nom"] == "mauvaise":
            raise SourceEnPanne("HTTP 500")
        return Recolte([nouvelle("Une nouvelle quelconque", "https://a.com/1")])

    cat = [{"nom": "bonne", "minutes": 5}, {"nom": "mauvaise", "minutes": 5}]
    b = veille.passer(depot, cat, lecteur)
    assert b["ajoutees"] == 1 and list(b["pannes"]) == ["mauvaise"]
    assert [s["etat"] for s in depot.sante(cat)] == ["ok", "en panne"]


def test_source_muette_signalee(depot):
    depot.enregistrer("t", Recolte([nouvelle("Une nouvelle", "https://a.com/1")]), T0)
    depot.enregistrer("t", Recolte(), T0 + timedelta(hours=30))
    assert depot.sante([{"nom": "t"}], T0 + timedelta(hours=30))[0]["etat"] == "silencieuse"


def test_espacement_apres_echecs(depot):
    s = {"nom": "t", "minutes": 5}
    assert veille.prochain_essai(s, {}) is None
    depot.enregistrer("t", Recolte(), T0)
    assert veille.prochain_essai(s, depot.etat_source("t")) == T0 + timedelta(minutes=5)
    for _ in range(3):
        depot.noter_echec("t", "x", T0)
    assert veille.prochain_essai(s, depot.etat_source("t")) == T0 + timedelta(minutes=40)
    for _ in range(9):
        depot.noter_echec("t", "x", T0)
    assert veille.prochain_essai(s, depot.etat_source("t")) == T0 + timedelta(minutes=60)


def test_mine_au_chili_classee_par_continent_avec_ses_actifs(depot):
    titre = "Codelco confirma fallecimiento de operario tras derrumbe en mina de cobre"
    n = sources.analyser_flux(f"<rss><item><title>{titre}</title><link>https://diario.cl/1</link></item></rss>",
                              {"nom": "x"})
    depot.enregistrer("x", Recolte(n), T0)
    assert not depot.evenements(a=T0)                          # un seul média : signalée, mais à confirmer
    e = depot.evenements(a=T0, a_confirmer=True)[0]
    assert not e["confirme"]
    assert e["continents"] == ["Amérique du Sud"] and "minerais" in e["categories"]
    assert {"HG=F", "ECH"} <= set(e["actifs"])
    assert not depot.evenements(a=T0, continent="Europe", a_confirmer=True)


def test_zone_maritime_sans_pays():
    assert geographie.mers("Tanker seized near Strait of Hormuz") == ["détroit d'Ormuz et golfe Persique"]
    assert geographie.continents([], ["mer Rouge et Bab el-Mandeb"]) == ["Afrique", "Asie"]


def test_pays_des_titres_et_des_sites():
    assert geographie.pays_du_titre("Blast in \u0130ran and in South Korea") == ["IR", "KS"]
    assert geographie.pays_du_titre("Nigeria: port strike") == ["NI"]
    assert geographie.pays_du_site("https://www.emol.cl/a") == ["CI"]
    assert geographie.pays_du_site("https://exemple.tv/a") == geographie.pays_du_site("https://a.com") == []


def test_couverture_montre_les_pays_muets(depot):
    depot.enregistrer("t", Recolte([nouvelle("Une nouvelle", "https://a.cl/1", pays=["CI"])]), T0)
    v = depot.couverture(a=T0)["Amérique du Sud"]
    assert v["articles"] == 1 and "Peru" in v["muets"] and "Chile" not in v["muets"]


def test_epreuves_valides():
    epreuves = epreuve.charger()
    assert {e["continent"] for e in epreuves if e["continent"]} == set(geographie.CONTINENTS) - {"Antarctique"}
    assert all(e["groupe"] in ("reglage", "examen") for e in epreuves)
    assert all(e.get("maritime") is None or e["maritime"] in geographie.MERS for e in epreuves)


def test_google_interroge_chaque_pays(monkeypatch):
    demandes = []

    def telecharger(url, params=None, **k):
        demandes.append(params["q"])
        if "Perú" in params["q"]:
            raise SourceEnPanne("HTTP 500")
        return None, RSS.encode()

    monkeypatch.setattr(sources, "telecharger", telecharger)
    monkeypatch.setattr(sources, "_GOOGLE", sources._Rythme())
    monkeypatch.setattr(sources._GOOGLE, "ECART_MIN_S", 0)
    monkeypatch.setattr(sources._GOOGLE, "ecart", 0)
    r = sources.lire_google({"nom": "g", "continent": "Amérique du Sud", "lot": 5}, {"curseur": "0"})
    assert len(demandes) == 5 and r.curseur == "5" and r.nouvelles[0].pays
    r = sources.lire_google({"nom": "g", "continent": "Amérique du Sud", "lot": 500}, {"curseur": "5"})
    assert any("Chile" in q for q in demandes) and r.curseur == "5" and "Peru" in r.avertissement


def test_mots_a_double_sens():
    def fort(titre, categorie):
        return criticite.par_titre(titre).get(categorie, 0) == 1.0

    assert not fort("Eisenkot strikes on a deal with rivals", "guerre")
    assert not fort("Coup de froid sur le Québec", "politique")
    assert fort("Missile strikes on Kyiv", "guerre") and fort("Military coup in Gabon", "politique")
    assert not criticite.rupture("Tornillos De Acero Inoxidable, Lote De 25, explosión de color")
    assert not fort("Town bans cryptocurrency mining", "minerais") and fort("Copper mining halted", "minerais")


TOUR = ["riyadh", "kingdom centre tower", "houthi"]


def test_meme_fait_en_plusieurs_langues(depot):
    depot.enregistrer("t", Recolte([
        nouvelle("Houthi missile hits Kingdom Tower in Saudi capital, 13 injured", "https://a.com/1", langue="eng",
                 pays=["SA"], entites=TOUR),
        nouvelle("Al menos 13 heridos en un ataque con misiles contra el rascacielos de Riad", "https://b.es/1",
                 langue="spa", pays=["SA"], entites=TOUR),
        nouvelle("Ракетный удар хуситов по небоскрёбу в столице, есть раненые", "https://c.ru/1", langue="rus",
                 pays=["SA"], entites=TOUR),
        nouvelle("Magnitude 6 earthquake strikes near Baghdad overnight", "https://d.com/1", pays=["IZ"]),
        nouvelle("Magnitude 6 earthquake strikes near Lima overnight", "https://d.com/2", pays=["PE"])]), T0)
    ev = depot.evenements(a=T0, seuil=40, a_confirmer=True)
    tour = [e for e in ev if "guerre" in e["categories"]]
    assert len(tour) == 1 and tour[0]["langues"] == ["eng", "rus", "spa"] and tour[0]["confirme"]
    assert len([e for e in ev if e["categories"][0] == "catastrophe"]) == 2       # deux pays, deux séismes


def test_une_depeche_recopiee_ne_fait_qu_une_version(depot):
    depot.enregistrer("t", Recolte([
        nouvelle(f"Oil pipeline explosion halts exports from Libya | Radio {k}", f"https://radio{k}.com/1", rupture=15)
        for k in range(20)]), T0)
    assert not depot.evenements(a=T0)
    e = depot.evenements(a=T0, seuil=60, a_confirmer=True)[0]
    assert len(e["medias"]) == 20 and e["versions"] == 1


def test_veille_annonce_une_fois_puis_a_la_confirmation():
    a = {"membres": ["x"], "confirme": False}
    b = {"membres": ["y", "x"], "confirme": True}
    vus = set()
    assert veille.nouvelles_affaires([a], vus) == [a] and veille.nouvelles_affaires([a], vus) == []
    assert veille.nouvelles_affaires([b], vus) == [b] and veille.nouvelles_affaires([b], vus) == []


def test_base_d_une_ancienne_version(tmp_path):
    import sqlite3
    from labo.information.nouvelles import depot as module
    c = sqlite3.connect(tmp_path / "v.sqlite")
    c.executescript(module.SCHEMA.replace(",\n  entites TEXT NOT NULL DEFAULT '[]'", ""))
    c.close()
    d = Depot(tmp_path / "v.sqlite")
    assert d.enregistrer("t", Recolte([nouvelle("Une nouvelle", "https://a.com/1")]), T0) == 1
    d.fermer()


def test_chocs_dans_chaque_langue_a_tour_de_role(monkeypatch):
    demandes = []

    def telecharger(url, params=None, **k):
        demandes.append((params["hl"], params["q"]))
        return None, RSS.encode()

    monkeypatch.setattr(sources, "telecharger", telecharger)
    monkeypatch.setattr(sources, "_GOOGLE", sources._Rythme())
    monkeypatch.setattr(sources._GOOGLE, "ECART_MIN_S", 0)
    monkeypatch.setattr(sources._GOOGLE, "ecart", 0)
    r = sources.lire_chocs({"nom": "c", "lot": 5}, {"curseur": "24"})
    assert r.curseur == "3" and len(set(demandes)) == 5 and all("when:1h" in q for _, q in demandes)
    sources.lire_medias({"nom": "m", "sites": ["cnbc.com"], "lot": 1}, {})
    assert "site:cnbc.com" in demandes[-1][1]


def test_un_titre_muet_affaiblit_les_themes():
    themes = {"WB_167_PORTS": 3}
    assert criticite.par_article("Cartera de regalo plateada", themes, "spa")["maritime"] < 0.6
    assert criticite.par_article("Λιμάνι του Πειραιά", themes, "ell")["maritime"] == 0.85   # langue que nos mots ignorent
    assert criticite.par_article("Tanker adrift", themes, "eng")["maritime"] == 1.0


def test_google_refuse_donc_on_se_tait(monkeypatch):
    appels = []

    def telecharger(url, params=None, **k):
        appels.append(params["q"])
        raise SourceEnPanne("HTTP 429")

    monkeypatch.setattr(sources, "telecharger", telecharger)
    monkeypatch.setattr(sources, "_GOOGLE", sources._Rythme())
    for _ in range(3):
        with pytest.raises(SourceEnPanne, match="429|pause"):
            sources.lire_chocs({"nom": "c", "lot": 5}, {})
    with pytest.raises(SourceEnPanne, match="pause"):
        sources.lire_medias({"nom": "m", "sites": ["cnbc.com"], "lot": 1}, {})
    assert len(appels) == 1 and sources._GOOGLE.ecart == 10
    etat = {"dernier_essai": iso(T0), "echecs": 9, "erreur": sources.PAUSE}
    assert veille.prochain_essai({"nom": "c", "minutes": 1}, etat) == T0 + timedelta(minutes=5)


def test_tournee_reprend_a_la_recherche_refusee():
    def lire_un(t):
        if t == "c":
            raise SourceEnPanne("HTTP 429")
        return [nouvelle(t, f"https://a.com/{t}")]

    r = sources._tournee({"lot": 4}, {}, list("abcde"), lire_un)
    assert len(r.nouvelles) == 2 and r.curseur == "2" and "429" in r.avertissement
