"""Données de marché : Yahoo Finance, mises en cache dans labo/cache/ (non versionné).

Format commun à tout le labo : DataFrame indexé par l'heure (America/Toronto),
colonnes o, h, l, c, v, triées, sans trou de prix.

Limites Yahoo : 5m -> ~60 jours, 1h -> ~730 jours, 1d -> tout l'historique.
Les prix sont ajustés des fractionnements d'actions, pas des dividendes.
"""
import os
import time as horloge
from datetime import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

TZ = ZoneInfo("America/Toronto")
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
PLAGE_MAX = {"1m": "7d", "5m": "60d", "15m": "60d", "30m": "60d", "1h": "730d", "1d": "max", "1wk": "max"}
DUREE = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h"}


class DonneesIndisponibles(Exception):
    """Yahoo n'a pas livré de prix : à signaler, jamais à remplacer par autre chose."""


def _est_crypto(ticker):
    return ticker.endswith(("-USD", "-CAD"))  # marché ouvert 24 h/24


def _telecharger_json(ticker, params, essais=3):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
    for k in range(essais):
        if k:
            horloge.sleep(2 ** k)
        try:
            r = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        except requests.RequestException as e:
            erreur = type(e).__name__
            continue
        if r.status_code == 200:
            resultat = r.json()["chart"]["result"]
            if resultat:
                return resultat[0]
            raise DonneesIndisponibles(f"{ticker} : réponse vide de Yahoo")
        erreur = f"HTTP {r.status_code}"
        if r.status_code not in (429, 500, 502, 503, 504):
            break
    raise DonneesIndisponibles(f"{ticker} : {erreur}")


def sans_bougie_en_cours(df, ticker, intervalle, maintenant=None):
    """Retire la dernière bougie si elle n'est pas terminée : sa clôture va encore changer."""
    if df.empty:
        return df
    maintenant = maintenant or pd.Timestamp.now(tz=TZ)
    debut = df.index[-1]
    if intervalle in DUREE:
        fin = debut + pd.Timedelta(DUREE[intervalle])
        if not _est_crypto(ticker):  # la dernière bougie horaire (15 h 30) finit avec la séance
            fin = min(fin, max(debut, debut.normalize() + pd.Timedelta(hours=16)))
    elif intervalle == "1d":
        fin = (debut.tz_convert("UTC").normalize() + pd.Timedelta(days=1) if _est_crypto(ticker)
               else debut.normalize() + pd.Timedelta(hours=16))
    else:
        jour = debut.normalize()
        fin = jour + pd.Timedelta(days=7 - jour.weekday())
    return df if fin <= maintenant else df.iloc[:-1]


def telecharger(ticker, intervalle="1d", plage=None, seance_reguliere=True):
    plage = plage or PLAGE_MAX.get(intervalle, "1y")
    if plage == "max":
        # Avec range=max, Yahoo rend des bougies mensuelles ou trimestrielles sans prévenir.
        params = {"period1": 0, "period2": int(horloge.time()), "interval": intervalle}
    else:
        params = {"range": plage, "interval": intervalle}
    res = _telecharger_json(ticker, params)
    recu = res.get("meta", {}).get("dataGranularity")
    if recu and recu != intervalle and {recu, intervalle} != {"60m", "1h"}:
        raise DonneesIndisponibles(f"{ticker} : bougies {recu} reçues au lieu de {intervalle}")
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({"o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"], "v": q["volume"]},
                      index=pd.to_datetime(res.get("timestamp") or [], unit="s", utc=True).tz_convert(TZ))
    df = df.dropna(subset=["o", "h", "l", "c"]).sort_index()
    df["v"] = df["v"].fillna(0)
    df = df[~df.index.duplicated(keep="last")]
    if seance_reguliere and not _est_crypto(ticker) and intervalle not in ("1d", "1wk"):
        t = df.index.time
        df = df[(t >= time(9, 30)) & (t < time(16, 0))]
    return sans_bougie_en_cours(df, ticker, intervalle)


def charger(ticker, intervalle="1d", plage=None, rafraichir=False, age_max_h=12):
    """Retourne les bougies, depuis le cache s'il a moins de `age_max_h` heures."""
    os.makedirs(CACHE, exist_ok=True)
    nom = f"{ticker.replace('/', '_')}_{intervalle}_{plage or 'max'}.csv"
    chemin = os.path.join(CACHE, nom)
    frais = os.path.exists(chemin) and horloge.time() - os.path.getmtime(chemin) < age_max_h * 3600
    if frais and not rafraichir:
        df = pd.read_csv(chemin, index_col=0)
        df.index = pd.to_datetime(df.index, utc=True).tz_convert(TZ)
        return df
    df = telecharger(ticker, intervalle, plage)
    df.to_csv(chemin)
    return df
