"""Briques mathématiques de base, réutilisées par l'indicateur maison."""
import numpy as np
import pandas as pd

from . import indicateur


@indicateur("rendement_log")
def rendement_log(df):
    r"""r_t = \ln(c_t / c_{t-1})"""
    return np.log(df["c"]).diff()


@indicateur("moyenne_mobile")
def moyenne_mobile(df, n=20, col="c"):
    r"""SMA_t = \frac{1}{n}\sum_{i=0}^{n-1} x_{t-i}"""
    return df[col].rolling(n, min_periods=n).mean()


@indicateur("moyenne_exp")
def moyenne_exp(df, n=20, col="c"):
    r"""EMA_t = \alpha x_t + (1-\alpha) EMA_{t-1},\ \alpha = 2/(n+1)"""
    return df[col].ewm(span=n, adjust=False, min_periods=n).mean()


@indicateur("vrai_range")
def vrai_range(df):
    r"""TR_t = \max(h_t - l_t,\ |h_t - c_{t-1}|,\ |l_t - c_{t-1}|)"""
    pc = df["c"].shift(1)
    return pd.concat([df["h"] - df["l"], (df["h"] - pc).abs(), (df["l"] - pc).abs()], axis=1).max(axis=1)


@indicateur("atr")
def atr(df, n=14):
    r"""ATR_t = moyenne de Wilder de TR sur n bougies (\alpha = 1/n)"""
    return vrai_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


@indicateur("volatilite")
def volatilite(df, n=20):
    r"""\sigma_t = \text{écart-type}(r_{t-n+1..t})"""
    return rendement_log(df).rolling(n, min_periods=n).std()


@indicateur("zscore")
def zscore(df, n=20, col="c"):
    r"""z_t = (x_t - \mu_t) / \sigma_t sur une fenêtre de n bougies"""
    x = df[col]
    m = x.rolling(n, min_periods=n).mean()
    s = x.rolling(n, min_periods=n).std()
    return (x - m) / s.replace(0, np.nan)


@indicateur("pente_regression")
def pente_regression(df, n=20, col="c"):
    r"""\beta_t = pente des moindres carrés de \ln x sur le temps, fenêtre n (en %/bougie)"""
    t = np.arange(n, dtype=float)
    t -= t.mean()
    den = (t ** 2).sum()
    y = np.log(df[col])
    return y.rolling(n, min_periods=n).apply(lambda w: (t * (w - w.mean())).sum() / den * 100, raw=True)


@indicateur("vwap_seance")
def vwap_seance(df):
    r"""VWAP_t = \sum p_i v_i / \sum v_i depuis l'ouverture du jour, p = (h+l+c)/3"""
    p = (df["h"] + df["l"] + df["c"]) / 3
    jour = df.index.date
    pv = (p * df["v"]).groupby(jour).cumsum()
    v = df["v"].groupby(jour).cumsum()
    return (pv / v.replace(0, np.nan)).fillna(df["c"])
