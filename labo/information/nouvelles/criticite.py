"""Tri des nouvelles : quelles informations peuvent faire bouger un marché ?

Règles simples et lisibles, pas une prédiction. Le score sert à classer, pas à trader.
Ces poids sont un jugement de départ : ils n'ont pas été mesurés sur des réactions de prix.

score d'un article  = poids de sa catégorie la plus forte x force du signal
                      + 5 par autre catégorie (2 au plus) + 10 si la source est officielle
score d'un événement = meilleur article + 5 par média supplémentaire (25 au plus)
"""
import re

SEUIL_CRITIQUE = 60

# categorie: (poids, mots cherchés dans le titre, thèmes GDELT)
CATEGORIES = {
    "crise_financiere": (65,
        r"bank run|bank failure|bailout|market crash|stocks? (?:plunge|crash|tumble)|circuit breaker|sovereign default|"
        r"debt default|krach (?:boursier|financier|du|de la|des)|faillite bancaire|panique bancaire|d[ée]faut de paiement|"
        r"ca[ií]da de la bolsa|b[öo]rsencrash",
        {"EPU_CATS_SOVEREIGN_DEBT_CURRENCY_CRISES", "ECON_BANKRUPTCY", "ECON_CURRENCY_RESERVES"}),
    "politique_monetaire": (60,
        r"(?:interest|policy|key|bank) rates?|rate (?:cut|hike|decision)s?|central bank|federal reserve|the fed|fomc|"
        r"bank of (?:canada|england|japan)|ecb|taux (?:directeur|d['’]int[ée]r[êe]t)s?|banque (?:du canada|centrale)|"
        r"bce|banco central|leitzins|zentralbank",
        {"EPU_POLICY_CENTRAL_BANK", "ECON_CENTRALBANK", "WB_1235_CENTRAL_BANKS", "ECON_INTEREST_RATES",
         "EPU_CATS_MONETARY_POLICY"}),
    "macro": (50,
        r"inflation|recession|r[ée]cession|cpi|gdp|pib|unemployment|jobless|payrolls?|ch[ôo]mage|"
        r"consumer prices|prix [àa] la consommation|inflaci[óo]n",
        {"ECON_INFLATION", "ECON_RECESSION", "ECON_UNEMPLOYMENT"}),
    "guerre": (55,
        r"airstrikes?|air strikes?|missiles?|invasion|invades?|declares? war|troops|ceasefire|drone (?:attack|strike)s?|"
        r"frappes?|cessez-le-feu|guerre|misiles?|guerra|raketen?|krieg",
        {"ARMEDCONFLICT", "CEASEFIRE", "BLOCKADE", "WB_2469_NUCLEAR_AND_CHEMICAL_WAR"}),
    "terrorisme": (50,
        r"terror(?:ist)? attack|bombing|car bomb|attentat|atentado|terroranschlag",
        {"TERROR"}),
    "commerce_sanctions": (55,
        r"tariffs?|sanctions?|export (?:ban|controls?)|trade (?:war|deal)|embargo|droits de douane|tarifs douaniers|"
        r"guerre commerciale|aranceles?|z[öo]lle",
        {"SANCTIONS", "ECON_TRADE_DISPUTE", "EPU_CATS_TRADE_POLICY", "ECON_BOYCOTT"}),
    "energie": (50,
        r"opec\+?|opep\+?|oil (?:price|output|supply|prices)|crude|pipeline|gas supply|power outage|blackout|"
        r"p[ée]trole|ol[ée]oduc|gazoduc|panne d['’][ée]lectricit[ée]|petr[óo]leo",
        {"ECON_OILPRICE", "ECON_NATGASPRICE", "ECON_ELECTRICALGRID", "MANMADE_DISASTER_WITHOUT_ELECTRICITY"}),
    "politique": (50,
        r"coup d['’][ée]tat|military coup|state of emergency|martial law|resigns?|impeach\w*|snap election|"
        r"[ée]tat d['’]urgence|loi martiale|d[ée]missionne|destitution|golpe de estado",
        {"STATE_OF_EMERGENCY", "POLITICAL_TURMOIL", "COUP"}),
    "catastrophe": (50,
        r"earthquake|tsunami|hurricane|typhoon|cyclone|volcan\w*|eruption|wildfires?|floods?|flooding|evacuat\w*|"
        r"s[ée]isme|ouragan|typhon|inondations?|incendies? de for[êe]t|terremoto|erdbeben",
        {"NATURAL_DISASTER_EARTHQUAKE", "NATURAL_DISASTER_TSUNAMI", "NATURAL_DISASTER_HURRICANE",
         "NATURAL_DISASTER_FLOOD", "NATURAL_DISASTER_FLOODS", "MANMADE_DISASTER_DAM_FAILURE", "EVACUATION"}),
    "cyber": (50,
        r"cyber ?-?attacks?|ransomware|data breach|hack(?:ed|ers?)|cyberattaques?|ran[çc]ongiciel|piratage|ciberataque",
        {"CYBER_ATTACK"}),
    "sante": (45,
        r"pandemic|epidemic|outbreak|pand[ée]mie|[ée]pid[ée]mie|pandemia|epidemia",
        {"HEALTH_PANDEMIC", "TAX_DISEASE_OUTBREAK"}),
    "entreprise": (50,
        r"bankruptcy|chapter 11|files for|profit warning|cuts? guidance|takeover|acquires?|acquisition|merger|recall|"
        r"trading halt(?:ed)?|sec charges|faillite|rach[èe]te|fusion|rappel de|avertissement sur r[ée]sultats|insolvenz",
        {"ECON_IPO"}),
    "crypto": (45,
        r"bitcoin|btc|ethereum|crypto\w*|stablecoins?",
        {"ECON_BITCOIN"}),
}
_MOTIFS = {c: re.compile(rf"(?<!\w)(?:{mots})(?!\w)", re.I) for c, (_, mots, _) in CATEGORIES.items()}


def par_titre(titre):
    return {c: 1.0 for c, m in _MOTIFS.items() if m.search(titre)}


def par_themes(themes_en_tete):
    """themes_en_tete : {thème GDELT: nombre de mentions au début de l'article}.

    Une seule mention peut être un détail : elle compte moitié moins.
    """
    r = {}
    for c, (_, _, codes) in CATEGORIES.items():
        n = max((themes_en_tete.get(t, 0) for t in codes), default=0)
        if n:
            r[c] = 0.85 if n >= 2 else 0.5
    return r


def fusionner(*signaux):
    r = {}
    for s in signaux:
        for c, force in s.items():
            r[c] = max(force, r.get(c, 0))
    return r


def score_article(categories, officiel=False):
    if not categories:
        return 0
    forces = sorted((CATEGORIES[c][0] * f for c, f in categories.items()), reverse=True)
    return round(min(100, forces[0] + 5 * min(2, len(forces) - 1) + (10 if officiel else 0)))


def score_evenement(meilleur_article, nb_medias):
    if not meilleur_article:
        return 0
    return min(100, meilleur_article + min(25, 5 * (nb_medias - 1)))
