"""Réunir en une seule « affaire » les événements qui racontent le même fait, même en langues différentes.

Le regroupement du dépôt compare les mots des titres : il réunit les copies, mais « Houthis hit Riyadh tower »
et « Ataque a torre de Riad » restent deux événements. Ici, on compare en plus les noms propres (villes,
personnes, organisations), que GDELT donne en anglais pour toutes les langues.

Les mots rares comptent plus que les mots courants (TF-IDF). Chaque événement est comparé au meilleur de chaque
affaire, jamais à ses voisins : une affaire ne peut donc pas grossir de proche en proche.
Rien n'est écrit : le calcul est refait à chaque lecture, avec ce qui était connu à l'instant demandé.
"""
import math
from collections import Counter, defaultdict

RESSEMBLANCE = 0.30     # cosinus minimal, titres et noms propres ensemble
RESSEMBLANCE_NOMS = 0.55
AUTRE_PAYS = 0.35       # freine la réunion de deux faits semblables dans des pays différents (deux séismes)
PART_COURANTE = 0.2     # un mot présent dans plus d'un événement sur cinq ne distingue rien
MOTS_GARDES = 40


def _profils(sacs):
    """{clé: [ensemble de mots par article]} -> {clé: vecteur normé}"""
    bruts = {}
    for cle, articles in sacs.items():
        n = Counter(m for a in articles for m in a)
        mini = max(1, 0.2 * len(articles))
        bruts[cle] = {m: k / len(articles) for m, k in n.items() if k >= mini}
    presence = Counter(m for v in bruts.values() for m in v)
    total, r = len(bruts), {}
    limite = max(PART_COURANTE * total, 5)
    for cle, v in bruts.items():
        poids = sorted(((f * math.log(1 + total / presence[m]), m) for m, f in v.items() if presence[m] <= limite),
                       reverse=True)[:MOTS_GARDES]
        norme = math.sqrt(sum(p * p for p, _ in poids)) or 1
        r[cle] = {m: p / norme for p, m in poids}
    return r


def reunir(ordre, sacs, noms, pays):
    """ordre : clés, de la plus importante à la moins importante. Rend [[chef, membre, ...], ...].

    sacs : {clé: [mots de chaque article]} ; noms : {clé: [mots de ses noms propres]} ; pays : {clé: codes}.
    Entre deux langues, les titres n'ont aucun mot commun : les noms propres seuls décident, avec plus d'exigence.
    """
    index, affaires = defaultdict(list), {}
    vues = [(_profils(sacs), RESSEMBLANCE, 0), (_profils(noms), RESSEMBLANCE_NOMS, 1)]
    for cle in ordre:
        proches = Counter()
        for profils, minimum, vue in vues:
            communs = Counter()
            for m, p in profils[cle].items():
                for chef, q in index[vue, m]:
                    communs[chef] += p * q
            for chef, x in communs.items():
                proches[chef] = max(proches[chef], x / minimum)
        choix, meilleur = None, 1
        for chef, x in proches.items():
            if x >= meilleur and pays[cle] and pays[chef] and not set(pays[cle]) & set(pays[chef]):
                x *= AUTRE_PAYS
            if x >= meilleur:
                choix, meilleur = chef, x
        if choix is None:
            affaires[cle] = [cle]
            for profils, _, vue in vues:
                for m, p in profils[cle].items():
                    index[vue, m].append((cle, p))
        else:
            affaires[choix].append(cle)
    return list(affaires.values())
