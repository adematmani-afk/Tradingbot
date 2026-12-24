"""Données de marché : Yahoo Finance, mises en cache dans labo/cache/ (non versionné).

Format commun à tout le labo : DataFrame indexé par l'heure (America/Toronto),
colonnes o, h, l, c, v, triées, sans trou de prix.

Limites Yahoo : 5m -> ~60 jours, 1h -> ~730 jours, 1d -> tout l'historique.
"""
import os
from datetime import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

TZ = ZoneInfo("America/Toronto")
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
PLAGE_MAX = {"1m": "7d", "5m": "60d", "15m": "60d", "30m": "60d", "1h": "730d", "1d": "max", "1wk": "max"}


def telecharger(ticker, intervalle="1d", plage=None, seance_reguliere=True):
    plage = plage or PLAGE_MAX.get(intervalle, "1y")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
    r = requests.get(url, params={"range": plage, "interval": intervalle},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({"o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"], "v": q["volume"]},
                      index=pd.to_datetime(res.get("timestamp") or [], unit="s", utc=True).tz_convert(TZ))
    df = df.dropna(subset=["o", "h", "l", "c"]).sort_index()
    df["v"] = df["v"].fillna(0)
    df = df[~df.index.duplicated(keep="last")]
    crypto = ticker.endswith(("-USD", "-CAD"))  # crypto : marché ouvert 24 h/24
    if seance_reguliere and not crypto and intervalle not in ("1d", "1wk"):
        t = df.index.time
        df = df[(t >= time(9, 30)) & (t < time(16, 0))]
    return df


def charger(ticker, intervalle="1d", plage=None, rafraichir=False):
    """Retourne les bougies, depuis le cache si possible."""
    os.makedirs(CACHE, exist_ok=True)
    nom = f"{ticker.replace('/', '_')}_{intervalle}_{plage or 'max'}.csv"
    chemin = os.path.join(CACHE, nom)
    if os.path.exists(chemin) and not rafraichir:
        df = pd.read_csv(chemin, index_col=0)
        df.index = pd.to_datetime(df.index, utc=True).tz_convert(TZ)
        return df
    df = telecharger(ticker, intervalle, plage)
    df.to_csv(chemin)
    return df
