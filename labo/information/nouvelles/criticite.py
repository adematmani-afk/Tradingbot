"""Tri des nouvelles : quelles informations peuvent faire bouger un marché ?

Règles simples et lisibles, pas une prédiction. Le score sert à classer, pas à trader.
Ces poids sont un jugement de départ : ils n'ont pas été mesurés sur des réactions de prix.

score d'un article  = poids de sa catégorie la plus forte x force du signal
                      + 5 par autre catégorie (2 au plus) + 15 si la source est officielle
                      + 15 (titre) ou 10 (thème) si l'article décrit une rupture : explosion, arrêt, saisie...
                      + 5 si une matière négociable est nommée (cuivre, pétrole, bitcoin...)
score d'un événement = meilleur article + 5 par média supplémentaire (25 au plus)
                      75 au moins si une rupture est reprise par 15 médias, même hors de toute catégorie :
                      c'est le filet pour ce que personne n'avait prévu.
"""
import json
import math
import os
import re

SEUIL_CRITIQUE = 75      # à lire tout de suite
SEUIL_IMPORTANT = 60     # à garder et à consulter
MEDIAS_DIFFUSION = 15
VERSIONS_CONFIRMEES = 3    # en dessous, et sans source officielle : « à confirmer »
RUPTURE_NETTE = 15        # choc décrit dans le titre lui-même

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "actifs.json"), encoding="utf-8") as f:
    ACTIFS = json.load(f)

# categorie: (poids, mots cherchés dans le titre, thèmes GDELT)
CATEGORIES = {
    "crise_financiere": (65,
        r"bank run|bank failure|bailout|market crash|stocks? (?:plunge|crash|tumble)|circuit breaker|sovereign default|"
        r"debt default|krach (?:boursier|financier|du|de la|des)|faillite bancaire|panique bancaire|d[ée]faut de paiement|"
        r"ca[ií]da de la bolsa|b[öo]rsencrash|"
        r"sell-?off|liquidity crisis|credit (?:crunch|downgrade)|margin calls?|d[ée]gringol\w*|обвал\w*|дефолт\w*|暴跌|熔断|デフォルト",
        {"EPU_CATS_SOVEREIGN_DEBT_CURRENCY_CRISES", "ECON_BANKRUPTCY", "ECON_CURRENCY_RESERVES"}),
    "politique_monetaire": (60,
        r"(?:interest|policy|key|bank) rates?|rate (?:cut|hike|decision)s?|central bank|federal reserve|the fed|fomc|"
        r"bank of (?:canada|england|japan)|ecb|taux (?:directeur|d['’]int[ée]r[êe]t)s?|banque (?:du canada|centrale)|"
        r"bce|leitzins|zentralbank|"
        r"powell|lagarde|macklem|ключев\w+ ставк\w+|центробанк\w*|美联储|央行|降息|加息|利上げ|利下げ|日銀|기준금리|suku bunga|faiz karar\w*",
        {"EPU_POLICY_CENTRAL_BANK", "ECON_CENTRALBANK", "WB_1235_CENTRAL_BANKS", "ECON_INTEREST_RATES",
         "EPU_CATS_MONETARY_POLICY"}),
    "macro": (50,
        r"inflation|recession|r[ée]cession|cpi|gdp|pib|unemployment|jobless|payrolls?|ch[ôo]mage|"
        r"consumer prices|prix [àa] la consommation|inflaci[óo]n|"
        r"trade deficit|retail sales|housing starts|budget deficit|arbeitslos\w*|инфляци\w*|通胀|物価",
        {"ECON_INFLATION", "ECON_RECESSION", "ECON_UNEMPLOYMENT",
         "EPU_CATS_FISCAL_POLICY", "EPU_CATS_DEBT_CEILING_GOV_SHUTDOWN", "ECON_DEBT"}),
    "guerre": (55,
        r"airstrikes?|air strikes?|missiles?|invasion|invades?|declares? war|troops|ceasefire|drone (?:attack|strike)s?|"
        r"frappes? (?:a[ée]riennes?|russes?|isra[ée]liennes?|am[ée]ricaines?|iraniennes?|de drones?)|cessez-le-feu|misiles?|"
        r"seiz(?:e|es|ed) (?:city|town|ship|vessel)|rebels?|bombarde\w*|raketenangriffe?|luftangriffe?|"
        r"ракетн\w+|беспилотник\w*|空袭|导弹|공습|غارات",
        {"ARMEDCONFLICT", "CEASEFIRE", "BLOCKADE", "WB_2469_NUCLEAR_AND_CHEMICAL_WAR",
         "WB_2433_CONFLICT_AND_VIOLENCE"}),
    "terrorisme": (50,
        r"terror(?:ist)? attack|bombing|car bomb|attentat|atentado|terroranschlag",
        {"TERROR"}),
    "commerce_sanctions": (55,
        r"tariffs?|sanctions?|export (?:ban|controls?)|trade (?:war|deal)|embargo|droits de douane|tarifs douaniers|"
        r"guerre commerciale|aranceles?|z[öo]lle|"
        r"export (?:restrictions?|quota|suspension)|bans? (?:on )?exports?|duties|suspend\w* (?:de )?(?:las )?exporta\w*|санкци\w*|пошлин\w*|关税|制裁|出口管制|関税|관세",
        {"SANCTIONS", "ECON_TRADE_DISPUTE", "EPU_CATS_TRADE_POLICY", "ECON_BOYCOTT"}),
    "energie": (50,
        r"opec\+?|opep\+?|oil (?:price|output|supply|prices)|crude|pipeline|gas supply|power outage|blackout|"
        r"p[ée]trole|ol[ée]oduc|gazoduc|panne d['’][ée]lectricit[ée]|petr[óo]leo|"
        r"refiner(?:y|ies)|raffinerie|lng|apag[ãa]o|apag[óo]n|corte de luz|power (?:cut|grid|failure)s?|stromausfall|отключени\w+ электро\w*|停电|停電|정전|нефт\w*|原油",
        {"ECON_OILPRICE", "ECON_NATGASPRICE", "ECON_ELECTRICALGRID", "MANMADE_DISASTER_WITHOUT_ELECTRICITY",
         "POWER_OUTAGE", "MANMADE_DISASTER_POWER_OUTAGE", "MANMADE_DISASTER_POWER_OUTAGES", "MANMADE_DISASTER_WITHOUT_POWER", "WB_509_NUCLEAR_ENERGY"}),
    "politique": (50,
        r"coup d['’][ée]tat|military coup|state of emergency|martial law|resigns?|impeach\w*|snap election|"
        r"[ée]tat d['’]urgence|loi martiale|d[ée]missionne|destitution|golpe de estado|"
        r"coup attempt|attempted coup|putsch|golpe militar|junta militar|ley marcial|kriegsrecht|riots?|[ée]meutes?|disturbios|unrest|uprising|переворот\w*|военн\w+ положени\w*|政变|戒严|戒嚴|계엄|戒厳令|انقلاب|nationali[sz]\w*|nacionaliza\w*|expropri\w*",
        {"STATE_OF_EMERGENCY", "POLITICAL_TURMOIL", "COUP",
         "VIOLENT_UNREST"}),
    "catastrophe": (50,
        r"earthquake|tsunami|hurricane|typhoon|cyclone|volcan\w*|eruption|wildfires?|floods?|flooding|evacuat\w*|"
        r"s[ée]isme|ouragan|typhon|inondations?|incendies? de for[êe]t|terremoto|erdbeben|"
        r"landslides?|mudslides?|glissement de terrain|deslizamiento|dam (?:collapse|breach|failure|burst)|землетрясени\w*|наводнени\w*|地震|津波|台风|台風|洪水|지진|زلزال|gempa|deprem|sismo|temblor",
        {"NATURAL_DISASTER_EARTHQUAKE", "NATURAL_DISASTER_TSUNAMI", "NATURAL_DISASTER_HURRICANE",
         "NATURAL_DISASTER_FLOOD", "NATURAL_DISASTER_FLOODS", "MANMADE_DISASTER_DAM_FAILURE", "EVACUATION",
         "NATURAL_DISASTER_TYPHOON", "NATURAL_DISASTER_LANDSLIDE", "NATURAL_DISASTER_LANDSLIDES", "NATURAL_DISASTER_FLOODING", "NATURAL_DISASTER_WILDFIRES", "NATURAL_DISASTER_CYCLONE", "NATURAL_DISASTER_VOLCANIC"}),
    "cyber": (50,
        r"cyber ?-?attacks?|ransomware|data breach|hack(?:ed|ers?)|cyberattaques?|ran[çc]ongiciel|piratage|ciberataque|"
        r"кибератак\w*|хакер\w*|网络攻击|サイバー攻撃|해킹",
        {"CYBER_ATTACK",
         "WB_670_ICT_SECURITY"}),
    "sante": (45,
        r"pandemic|epidemic|outbreak|pand[ée]mie|[ée]pid[ée]mie|pandemia|epidemia",
        {"HEALTH_PANDEMIC", "TAX_DISEASE_OUTBREAK"}),
    "entreprise": (50,
        r"bankruptcy|chapter 11|files for|profit warning|cuts? guidance|takeover|acquires?|acquisition|merger|recall|"
        r"trading halt(?:ed)?|sec charges|faillite|rach[èe]te|fusion|rappel de|avertissement sur r[ée]sultats|insolvenz|"
        r"earnings|quarterly (?:results|profit|loss)|layoffs?|job cuts|buyback|ipo|delist\w*|short seller|ceo (?:quits|steps down|fired)|r[ée]sultats trimestriels|licenciements?|suppressions? d['’]emplois?|opa|банкротств\w*|破产|裁员|収益|決算",
        {"ECON_IPO",
         "ECON_EARNINGSREPORT"}),
    "crypto": (45,
        r"bitcoin|btc|ethereum|crypto\w*|stablecoins?|"
        r"ether|solana|binance|coinbase|tether|биткоин\w*|криптовалют\w*|比特币|加密货币|ビットコイン|仮想通貨|비트코인",
        {"ECON_BITCOIN"}),
    "minerais": (55,
        r"(?:gold|copper|coal|lithium|nickel|cobalt|coltan|iron|uranium|silver|zinc|tin|diamond) mines?|"
        r"mine (?:collapse|accident|disaster|explosion|closure|shutdown|strike|blast|flood)\w*|(?:trapped|killed) miners?|"
        r"miners|(?<!crypto )(?<!cryptocurrency )(?<!bitcoin )mining|smelters?|rare[- ]earths?|critical minerals?|lithium|cobalt|nickel|gallium|germanium|coltan|"
        r"miner[oa]s?|miner[ií]a|minera[çc][ãa]o|litio|cobre|yacimiento|mini[èe]re?s?|mineurs? (?:tu|bloqu|pi[ée]g)\w*|"
        r"minerais?|terres rares|tierras raras|bergwerk\w*|grube|шахт\w*|рудник\w*|горняк\w*|煤矿|矿山|矿难|锂|稀土|鉱山|"
        r"tambang|منجم",
        {"WB_1699_METAL_ORE_MINING", "WB_895_MINING_SYSTEMS", "WB_2934_COPPER", "WB_2936_GOLD", "WB_2931_IRON",
         "WB_2938_TIN", "ENV_MINING", "ENV_METALS", "WB_1700_NONMETALLIC_MINERAL_MINING_AND_QUARRYING"}),
    "industrie": (45,
        r"factor(?:y|ies)|(?:chemical|steel|car|auto|battery|chip|power|cement|fertili[sz]er) plants?|semiconductors?|"
        r"chip ?makers?|supply chains?|shortages?|shipyards?|usines?|p[ée]nurie|f[áa]bricas?|"
        r"завод\w*|工厂|工場|芯片|半导体|半導体|공장",
        {"SHORTAGE", "MANMADE_DISASTER_EXPLOSION", "MANMADE_DISASTER_FACTORY_FIRE"}),
    "militaire": (50,
        r"nav(?:y|al)|warships?|aircraft carrier|submarines?|fighter jets?|military (?:exercise|drill|base|aid|buildup)s?|"
        r"mobili[sz]ation|army|armed forces|nato|otan|defen[cs]e (?:minister|spending|contract)|arms (?:deal|sale)s?|"
        r"nuclear (?:test|weapon)s?|marine de guerre|arm[ée]e|sous-marins?|navire de guerre|ej[ée]rcito|armada|fuerzas armadas|"
        r"bundeswehr|военн\w*|арми\w*|флот\w*|军舰|军演|海军|自衛隊|북한|جيش",
        {"MILITARY", "MILITARY_COOPERATION", "SLFID_MILITARY_SPENDING"}),
    "maritime": (55,
        r"(?:cargo|container|merchant|bulk)[- ]?(?:ship|vessel|carrier)s?|tankers?|seaports?|dockworkers?|longshoremen|"
        r"shipping (?:lane|route|line|compan|disruption|rate)\w*|piracy|pirates|vessels?|(?:undersea|subsea|submarine) cables?|"
        r"hijack\w*|blockade|strait|houthis?|navires?|p[ée]troliers?|cargos?|porte-conteneurs|d[ée]troit|puertos?|buques?|"
        r"frachter|kaapel\w*|судн\w*|танкер\w*|港口|货轮|海峡|港|سفينة|ميناء",
        {"MARITIME_INCIDENT", "MARITIME_PIRACY", "PIRACY", "WB_167_PORTS"}),
    "transport": (45,
        r"bridge (?:collaps|clos)\w*|rail(?:way|road)? (?:strike|lockout|shutdown|stoppage)\w*|(?:airport|airspace) (?:clos|shut)\w*|"
        r"flights? (?:cancel|ground|suspend)\w*|derail\w*|plane crash|gr[èe]ve (?:sncf|des transports|du rail)|"
        r"d[ée]raillement|espace a[ée]rien|effondrement d['’]un pont",
        {"RAIL_INCIDENT", "AVIATION_INCIDENT", "MANMADE_DISASTER_PLANE_CRASH", "MANMADE_DISASTER_DERAILMENT",
         "MANMADE_DISASTER_TRAIN_DERAILMENT", "MANMADE_DISASTER_BRIDGE_COLLAPSE"}),
    "numerique": (50,
        r"(?:it|internet|cloud|network|global|system) outages?|internet (?:shutdown|blackout)|"
        r"panne (?:informatique|mondiale|d['’]internet)|ca[íi]da (?:mundial|global)|сбо[йя]\w*|系统故障",
        {"WB_667_ICT_INFRASTRUCTURE"}),
    "agriculture": (45,
        r"wheat|soybeans?|cocoa|coffee (?:price|crop)s?|grain|crop (?:failure|loss)\w*|fertili[sz]ers?|bird flu|swine fever|"
        r"drought|famine|bl[ée]|s[ée]cheresse|c[ée]r[ée]ales|sequ[íi]a|cosechas?|d[üu]rre|зерн\w*|засух\w*|干旱|小麦",
        {"FOOD_SECURITY", "NATURAL_DISASTER_DROUGHT", "WB_1967_AGRICULTURAL_RISK_AND_SECURITY"}),
    "social": (45,
        r"(?:general|national|port|dock|rail|teachers?|workers?|union|miners?) strikes?|walkouts?|lockouts?|gr[èe]ves?|"
        r"d[ée]brayage|huelgas?|paro nacional|streik\w*|забастовк\w*|罢工|파업",
        {"STRIKE"}),
    "reglementation": (45,
        r"antitrust|class action|sec (?:sues|approves|probe)|regulators?|fined|billion fine|monopoly|supreme court|"
        r"autorit[ée] de la concurrence|amende|recours collectif|multa|unconstitutional|inconstitu\w*|反垄断",
        {"EPU_CATS_FINANCIAL_REGULATION"}),
    "marches": (45,
        r"stock markets?|wall street|s&p 500|nasdaq|dow jones|tsx|ftse|nikkei|hang seng|sensex|shares? (?:jump|surge|plunge|drop|"
        r"soar|slump|tumble|sink|rall|fall|rise)\w*|stocks? (?:jump|surge|soar|slump|rall|fall|rise|drop|sink)\w*|"
        r"bourses?|bolsa|b[öo]rse|aktien?|акци\w*|биржа|股市|股价|株価|주가|gold prices?|bond yields?|etfs?",
        {"ECON_STOCKMARKET", "ECON_GOLDPRICE"}),
    "devises": (45,
        r"(?:dollar|euro|yen|yuan|peso|rupee|lira|ruble|loonie) (?:jump|surge|plunge|drop|soar|slump|tumble|fall|rise|hits?|weak|"
        r"strength)\w*|devaluation|currency (?:crisis|peg)|capital controls|d[ée]valuation|devaluaci[óo]n|курс\w? (?:доллара|рубля)|"
        r"人民币|円安|円高|환율",
        {"ECON_CURRENCY_EXCHANGE_RATE"}),
}
# Mots à double sens (« strikes a deal », « attaque » d'un politicien, « coup » en français, « port » USB) :
# seuls, ils ne donnent qu'un demi-signal. Les thèmes GDELT, tirés du texte entier, confirment ou non.
AMBIGUS = {
    "guerre": r"offensive|captures?|strikes? (?:on|against)|attacks? (?:on|against)|frappes?|guerre|guerra|krieg|ataques?|"
              r"raketen?|angriffe?|удар\w*|войн\w*|ракет\w*|атак\w*|战争|攻撃|هجوم|حرب",
    "politique_monetaire": r"banco central",
    "crise_financiere": r"downgrades?|desplome\w*|plunge\w*",
    "politique": r"coup|junta|martial",
    "minerais": r"mines?|minas?|maden\w*",
    "militaire": r"marine",
    "maritime": r"ports?|puertos?|hafen|schiff\w*|порт\w{0,2}",
    "industrie": r"manufacturing|fabrik\w*|werk",
    "numerique": r"data cent(?:er|re)s?|aws|azure",
}
# Titres sans fait nouveau : cours du jour, conseils, annonces de vente, rétrospectives, faits divers jugés.
_ROUTINE = re.compile(
    r"(?<!\w)(?:explainer|explained|what to know|things to know|everything we know|here['’]s (?:what|why|how)|how to|"
    r"stocks? to (?:buy|watch)|price (?:today|prediction|forecast)|rates? today|(?:gold|silver|petrol|diesel)\W+(?:\w+\W+){0,3}"
    r"(?:prices?|rates?) today|horoscope|news summary|in the news today|world news|newsletter|podcast|opinion|editorial|"
    r"op-ed|book review|movie|tv series|anniversary|court told|sentenced|on trial|recipe|giveaway|coupon|"
    r"prices? today|cost and profit|rangebound|what to expect|"
    r"(?:ahead of|awaits?|awaiting|eyes|before) (?:\w+\W+){0,4}(?:fed|fomc|boc|ecb|rates?|decisions?|earnings|cpi|data)|"
    r"live updates|ce qu['’]il faut savoir|pourquoi|comment|tribune|[ée]ditorial|anniversaire|"
    r"por qu[ée]|c[óo]mo|qu[ée] es|opini[óo]n|aniversario|cu[áa]les son|"
    r"warum|kommentar|aktie|(?:pack|lote|lot|set) (?:de|of) \d+|acero inoxidable|acier inox|edelstahl|\d+ ?(?:mm|cm|pcs)|"
    r"(?:gold|silver|crypto\w*|bitcoin|ethereum) price|to (?:announce|report) (?:\w+ )?(?:quarter\w*|results)|"
    r"market (?:size|report|share|outlook|forecast))(?!\w)|财经早餐|早参|早报|今日金价", re.I)
MALUS_ROUTINE = 25

# Ce qui casse une situation normale. Seul, ce signal ne classe rien ; avec une catégorie, il l'aggrave.
_RUPTURE = re.compile(
    r"(?<!\w)(?:collaps\w*|explo(?:sion|des?|ded)\w*|blasts?|trapped|kill(?:ed|s)|dead|deadly|halt(?:s|ed)?|suspend(?:s|ed)?|"
    r"shut(?:s|down)?|shutdown|clos(?:es|ure)|seiz(?:es?|ed|ure)|hijack\w*|sever(?:ed|s)|cables? cut|damaged|ban(?:s|ned)?|block(?:s|ed|ade)|"
    r"attack(?:s|ed)?|struck|outage|blackout|breaking|emergency|force majeure|crash(?:es|ed)?|evacuat\w*|sinks?|sunk|"
    r"effondre\w*|explose\w*|bloqu[ée]\w*|suspen[ds]\w*|ferm(?:e|eture|[ée]e?)|saisi\w*|coup[ée]e?s|attaque\w*|morts?|tu[ée]s|interdi\w*|"
    r"urgence|panne|derrumbe\w*|explosi[óo]n|atrapad\w*|muert\w*|muere\w*|fallecid\w*|suspend\w*|cierr\w*|ataque|apag[óo]n|"
    r"desab\w*|einsturz\w*|eingest[üu]rzt|tote|gesperrt|angriff\w*|besch[äa]digt|взрыв\w*|обруш\w*|погиб\w*|"
    r"sinking|ablaze|on fire|inundad\w*|riada|rescat\w*|plung\w*|tumbl\w*|spik(?:es?|ed)|surg(?:es?|ed)|soar\w*|slump\w*|bondi\w*|s['’]envole\w*|chut(?:e|ent)|despl?om\w*|"
    r"останов\w*|атак\w*|захват\w*|авари\w*)(?!\w)|爆炸|坍塌|停产|袭击|死亡|被困|爆発|崩落|停止|폭발|붕괴|انفجار|انهيار", re.I)
THEMES_RUPTURE = {
    "CLOSURE", "STRIKE", "EVACUATION", "SEIZE", "BLOCKADE", "STATE_OF_EMERGENCY", "POWER_OUTAGE", "MARITIME_PIRACY", "SHORTAGE",
    "RAIL_INCIDENT", "AVIATION_INCIDENT", "CYBER_ATTACK", "MANMADE_DISASTER_EXPLOSION", "MANMADE_DISASTER_POWER_OUTAGE",
    "NATURAL_DISASTER_EARTHQUAKE", "NATURAL_DISASTER_TSUNAMI", "NATURAL_DISASTER_LANDSLIDE", "MANMADE_DISASTER_COLLAPSE",
    "MANMADE_DISASTER_BUILDING_COLLAPSE", "MANMADE_DISASTER_DAM_FAILURE", "VIOLENT_UNREST"}
_MATIERES = {m: (re.compile(rf"(?<!\w)(?:{x['mots']})(?!\w)", re.I), frozenset(x["themes"]))
             for m, x in ACTIFS["matieres"].items()}


def _compiler(mots):
    # Le chinois, le japonais et le thaï s'écrivent sans espaces : pas de limite de mot pour eux.
    cjk = [m for m in mots.split("|") if re.fullmatch(r"[\u3040-\u30ff\u3400-\u9fff]+", m)]
    motif = rf"(?<!\w)(?:{mots})(?!\w)"
    return re.compile(motif + ("|" + "|".join(cjk) if cjk else ""), re.I)


_MOTIFS = {c: _compiler(mots) for c, (_, mots, _) in CATEGORIES.items()}
_MOTIFS_AMBIGUS = {c: _compiler(mots) for c, mots in AMBIGUS.items()}


def par_titre(titre):
    r = {c: 0.5 for c, m in _MOTIFS_AMBIGUS.items() if m.search(titre)}
    r.update({c: 1.0 for c, m in _MOTIFS.items() if m.search(titre)})
    r.update({_CATEGORIE_DE[m]: 1.0 for m, (motif, _) in _MATIERES.items() if motif.search(titre)})
    return r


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


LANGUES_LUES = {"eng", "fra", "spa", "por", "deu", "rus", "zho", "jpn", "kor"}


def par_article(titre, themes_en_tete, langue):
    """Titre et thèmes ensemble. Un titre muet, dans une langue que nos mots couvrent, affaiblit les thèmes :

    GDELT voit parfois un « port » ou une « attaque » dans une annonce de vente ou une nécrologie.
    """
    titre_seul, themes = par_titre(titre), par_themes(themes_en_tete)
    if not titre_seul and langue in LANGUES_LUES:
        themes = {c: 0.7 * f for c, f in themes.items()}
    return fusionner(themes, titre_seul)


def fusionner(*signaux):
    r = {}
    for s in signaux:
        for c, force in s.items():
            r[c] = max(force, r.get(c, 0))
    return r


def routine(titre):
    return bool(_ROUTINE.search(titre))


def rupture(titre, themes_en_tete=None):
    """0, 10 ou 15 ; un titre de routine ne décrit jamais un choc."""
    if routine(titre):
        return 0
    if _RUPTURE.search(titre):
        return 15
    return 10 if THEMES_RUPTURE & set(themes_en_tete or ()) else 0


# Une matière nommée dans le titre en fait le sujet de l'article.
_CATEGORIE_DE = {m: x["categorie"] for m, x in ACTIFS["matieres"].items()}


def matieres(titre, themes_en_tete=None):
    """Matières ou secteurs négociables nommés par l'article."""
    themes_en_tete = themes_en_tete or {}
    return [m for m, (motif, themes) in _MATIERES.items()
            if motif.search(titre) or any(themes_en_tete.get(t, 0) >= 2 for t in themes)]


def actifs(noms_matieres, categories, pays_iso_ou_fips, limite=8):
    """Symboles à surveiller, du plus direct au plus large. Sans sens ni signal."""
    r = [a for m in noms_matieres for a in ACTIFS["matieres"][m]["actifs"]]
    if categories:
        r += [a for c in pays_iso_ou_fips for a in ACTIFS["pays"].get(c, [])]
        r += [a for c in list(categories)[:2] for a in ACTIFS["categories"].get(c, [])]
    return list(dict.fromkeys(r))[:limite]


def score_article(categories, officiel=False, force_rupture=0, nb_matieres=0, de_routine=False):
    if not categories:
        return 0
    forces = sorted((CATEGORIES[c][0] * f for c, f in categories.items()), reverse=True)
    score = forces[0] + 5 * min(2, len(forces) - 1) + (15 if officiel else 0) + force_rupture + (5 if nb_matieres else 0)
    return round(max(0, min(100, score) - (MALUS_ROUTINE if de_routine else 0)))


def score_evenement(meilleur_article, versions, force_rupture=0):
    """versions : nombre de titres différents, chacun d'un média différent."""
    score = min(100, meilleur_article + min(25, round(5 * math.log2(versions)))) if meilleur_article else 0
    if force_rupture >= RUPTURE_NETTE and versions >= MEDIAS_DIFFUSION:
        score = max(score, SEUIL_CRITIQUE)
    return score
