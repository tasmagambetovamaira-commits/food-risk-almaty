"""
Шаг 8, часть C. Города: ИПЦ продуктов Алматы, Астаны, Шымкента и цены 4 овощей по 20 городам.

1. Сезоны январь–апрель (накопленный рост) по годам для трёх городов; корреляция сезонов; частота дорогих весен
   по каждому городу с СОБСТВЕННЫМ порогом T_excl (75-й процентиль весен до года решения без 2015, 2016, 2022 —
   items.calm_threshold, как 4,88 и D18). Порог считается при ≥ 3 прошлых не шоковых сезонах (наш минимум).
2. ar1_seasonal без изменений спецификации, оценённая на ряде каждого города: бэктест сезона как D1/D18 — моменты
   nov (данные по октябрь, основной) и feb (данные по январь); правило R2 (q75 прошлых ошибок, ≥ 3) против «всегда» и
   «никогда», потеря 3·пропуски + 1·ложные тревоги. Шымкент — ряд с 2018-06: прогноз только если до origin ≥ 24 мес.
3. Средние розничные цены 4 овощей по 20 городам за последний месяц (retail_prices_monthly.csv) — без прогнозов.

Выход: outputs/cities_seasons.csv, outputs/cities_backtest.csv, outputs/cities_veg_prices.csv
Запуск: python src/cities.py
AI-assisted: see AI_USE entry A31; reviewed and tested by [имена].
"""

from pathlib import Path

import numpy as np
import pandas as pd

import models
from decision_value import season_forecast, score
from explore import SHOCK_YEARS
from items import MIN_PAST_SEASONS, calm_threshold, jan_apr

DATA = Path("data/processed/monthly.csv")
RETAIL = Path("data/processed/retail_prices_monthly.csv")
OUT = Path("outputs")
CITIES = {"almaty": "Алматы", "astana": "Астана", "shymkent": "Шымкент"}
VEG = {"Картофель": "potato", "Лук репчатый": "onion", "Морковь": "carrot", "Капуста белокочанная": "cabbage"}
MIN_THR_SEASONS = 3
MIN_HISTORY_MONTHS = 24
FIRST_SEASON, EVAL_FROM, LAST = 2015, 2018, 2026


def seasons_table(df):
    ja = {c: jan_apr(df[f"food_{c}"].dropna()) for c in CITIES}
    rows = []
    for c, s in ja.items():
        for y, v in s.items():
            calm_past = s.drop(SHOCK_YEARS, errors="ignore")
            calm_past = calm_past[calm_past.index < y]
            thr = calm_threshold(s, before=y) if len(calm_past) >= MIN_THR_SEASONS else np.nan
            rows.append({"city": c, "city_ru": CITIES[c], "season": y, "janapr_growth": v, "threshold_T_excl": thr,
                         "bad": (v > thr) if pd.notna(thr) else None, "shock_year": y in SHOCK_YEARS})
    return pd.DataFrame(rows), ja


def backtest(df, st):
    rows = []
    for c in CITIES:
        col = f"food_{c}"
        models.TARGET = col
        first_valid = df[col].first_valid_index()
        ja = st[st.city == c].set_index("season")
        for moment in ("nov", "feb"):
            errs = []
            for season in range(FIRST_SEASON, LAST + 1):
                if season not in ja.index:
                    continue
                month, shift = {"nov": (10, -1), "feb": (1, 0)}[moment]
                origin = pd.Timestamp(season + shift, month, 1)
                if (origin.year - first_valid.year) * 12 + origin.month - first_valid.month + 1 < MIN_HISTORY_MONTHS:
                    continue
                point, _ = season_forecast(df, season, moment)
                actual, thr = ja.loc[season, "janapr_growth"], ja.loc[season, "threshold_T_excl"]
                q75 = np.quantile(errs, 0.75) if len(errs) >= MIN_PAST_SEASONS else np.nan
                rows.append({"city": c, "moment": moment, "season": season, "point": point, "actual": actual,
                             "threshold": thr, "q75_err": q75, "past_errors": len(errs)})
                errs.append(actual - point)
    models.TARGET = "food_almaty"
    d = pd.DataFrame(rows)
    d["bad"] = d.actual > d.threshold
    d["R2"] = d.point + d.q75_err > d.threshold
    return d


def summary(d):
    e = d[(d.season >= EVAL_FROM) & d.threshold.notna() & d.q75_err.notna()]
    rows = []
    for (c, m), g in e.groupby(["city", "moment"]):
        r = {"city": c, "city_ru": CITIES[c], "moment": m, "seasons": f"{g.season.min()}–{g.season.max()}",
             "n": len(g), "bad": int(g.bad.sum()), "s": g.bad.mean(), "mae_point": (g.actual - g.point).abs().mean()}
        for rule, sig in {"R2": g.R2, "always": pd.Series(True, g.index), "never": pd.Series(False, g.index)}.items():
            sc = score(g.bad, sig)
            r.update({f"{rule}_hits": sc["hits"], f"{rule}_false": sc["false_alarms"], f"{rule}_misses": sc["misses"],
                      f"{rule}_loss": sc["loss"]})
        r["R2_minus_always"] = r["R2_loss"] - r["always_loss"]
        rows.append(r)
    return pd.DataFrame(rows)


def veg_prices():
    r = pd.read_csv(RETAIL)
    last = r.month.max()
    v = r[(r.month == last) & r.item.isin(VEG)]
    t = v.pivot_table(index="city", columns="item", values="price_kzt", aggfunc="first").rename(columns=VEG)
    t = t[list(VEG.values())]
    cities = t.drop(index="Республика Казахстан", errors="ignore")
    for k in VEG.values():
        t[f"rank_{k}"] = cities[k].rank(method="min").reindex(t.index)       # 1 — самая низкая цена
    t["sum_4veg_kzt"] = t[list(VEG.values())].sum(axis=1)
    t["rank_sum"] = cities[list(VEG.values())].sum(axis=1).rank(method="min").reindex(t.index)
    t.insert(0, "month", last)
    return t.sort_values("sum_4veg_kzt").reset_index(), last


def main():
    df = pd.read_csv(DATA, index_col="month", parse_dates=True)
    st, ja = seasons_table(df)
    st.round(3).to_csv(OUT / "cities_seasons.csv", index=False)
    d = backtest(df, st)
    sm_ = summary(d)
    d.round(3).to_csv(OUT / "cities_backtest_seasons.csv", index=False)
    sm_.round(3).to_csv(OUT / "cities_backtest.csv", index=False)
    vp, last = veg_prices()
    vp.round(0).to_csv(OUT / "cities_veg_prices.csv", index=False)
    pd.set_option("display.width", 220)
    print("OK: outputs/cities_seasons.csv, cities_backtest.csv, cities_backtest_seasons.csv, cities_veg_prices.csv")
    w = pd.DataFrame(ja)
    print("\nСезоны январь–апрель, %:")
    print(w.round(2).to_string())
    print("\nКорреляция сезонов (общие годы):")
    print(w.corr().round(2).to_string(), "\nчисло общих лет:", {f"{a}-{b}": int(w[[a, b]].dropna().shape[0])
                                                                 for a, b in [("almaty", "astana"), ("almaty", "shymkent"), ("astana", "shymkent")]})
    calm = w.drop(SHOCK_YEARS, errors="ignore")
    print("Корреляция без шоковых лет:\n", calm.corr().round(2).to_string())
    e = st[st.season.between(EVAL_FROM, LAST) & st.threshold_T_excl.notna()].copy()
    e["bad"] = e["bad"].astype(bool)
    print("\nЧастота дорогих весен (свой порог T_excl), 2018–2026:")
    print(e.groupby("city").agg(seasons=("season", lambda s: f"{s.min()}–{s.max()}"), n=("bad", "size"),
                                bad=("bad", "sum")).assign(share=lambda x: (x.bad / x.n).round(2)).to_string())
    print("\nБэктест сезона ar1_seasonal по городам:")
    print(sm_.round(2).to_string(index=False))
    print(f"\nЦены 4 овощей, {last}, ₸/кг:")
    print(vp.to_string(index=False))


if __name__ == "__main__":
    main()
