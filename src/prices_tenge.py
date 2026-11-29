"""
Шаг 7 (этап 2). Цены в тенге: последняя розничная цена в Алматы и прогноз цены на январь–апрель 2027.

Цена сейчас — средняя розничная цена БНС, г. Алматы (data/processed/retail_prices_monthly.csv), последний месяц.
Прогноз цены на месяц m = цена сейчас × (1 + накопленный прогноз роста ИПЦ товара от месяца цены до m / 100),
модель ar1_seasonal из шага 2 (outputs/items_forecast.csv, origin = последний месяц данных).
80% интервал — эмпирические ошибки ТОЙ ЖЕ величины (накопленный рост от октября до m) в прошлых прогнозах из
октября того же rolling-origin бэктеста (outputs/items_backtest_detail.csv): точка + 10-й / 90-й процентиль
ошибок. Ошибок 12 (октябри 2014–2025) < 24 — интервал условный.
Проверка: месячный рост розничной цены против ИПЦ товара за 2021-01 … 2026-10 (месяцы с break_before — разрыв
методики, ledger/data_audit.md 2.7, 2.8 — исключены).

Выход: outputs/prices_tenge.csv, outputs/prices_vs_cpi.csv
Запуск: python src/prices_tenge.py
AI-assisted: see AI_USE entry A30; reviewed and tested by [имена].
"""

from pathlib import Path

import numpy as np
import pandas as pd

from items import ITEMS_RU

RETAIL = Path("data/processed/retail_prices_monthly.csv")
DATA = Path("data/processed/monthly.csv")
OUT = Path("outputs")
CITY = "Алматы"
# Товар ИПЦ → позиция средних розничных цен БНС (то же название в обоих макетах; retail_item_map.csv)
RETAIL_ITEM = {"potato": "Картофель", "cabbage": "Капуста белокочанная", "onion": "Лук репчатый", "carrot": "Морковь",
               "flour": "Мука пшеничная высшего сорта", "sugar": "Сахар-песок", "eggs": "Яйца 1 категория",
               "beef": "Говядина с костями", "chicken": "Окорочка куриные", "milk": "Молоко пастеризованное 2,5%",
               "oil": "Масло подсолнечное"}
MIN_ERRORS = 24
COMPARE_FROM = "2021-01"


def cum(g):
    """Накопленный рост, % из ряда месячных ростов, %."""
    return (np.prod(1 + np.asarray(g, float) / 100) - 1) * 100


def october_cum_errors(detail, item, h):
    """Ошибки (факт − прогноз) накопленного роста за h месяцев после октябрьского origin, ar1_seasonal."""
    d = detail[(detail["item"] == item) & (detail.model == "ar1_seasonal") & (detail.origin.dt.month == 10)]
    out = []
    for o, g in d.groupby("origin"):
        g = g.sort_values("h")
        if len(g) >= h and (g.h.iloc[:h] == np.arange(1, h + 1)).all():
            out.append(cum(g.actual.iloc[:h]) - cum(g.forecast.iloc[:h]))
    return np.array(out)


def retail_series(r, name):
    g = r[(r.city == CITY) & (r.item == name)].sort_values("month").set_index("month")
    return g


def main():
    r = pd.read_csv(RETAIL)
    fc = pd.read_csv(OUT / "items_forecast.csv")
    fc = fc[fc.model == "ar1_seasonal"]
    detail = pd.read_csv(OUT / "items_backtest_detail.csv", parse_dates=["origin", "month"])
    cpi = pd.read_csv(DATA, index_col="month", parse_dates=True)
    rows, cmp_rows = [], []
    for item, name in RETAIL_ITEM.items():
        g = retail_series(r, name)
        last_month, price, unit = g.index[-1], g.price_kzt.iloc[-1], g.unit.iloc[-1]
        f = fc[fc["item"] == item].sort_values("month")
        assert f.month.iloc[0] == (pd.Period(last_month, "M") + 1).strftime("%Y-%m"), f"{item}: прогноз не с месяца после цены"
        for h, m in enumerate(f.month, start=1):
            if m < "2027-01":
                continue
            point = cum(f.point.iloc[:h])
            e = october_cum_errors(detail, item, h)
            rows.append({"item": item, "item_ru": ITEMS_RU[item], "retail_item": name, "unit": unit,
                         "price_month": last_month, "price_now": price, "month": m, "h": h,
                         "cum_growth_pct": point, "price_point": price * (1 + point / 100),
                         "price_lo80": price * (1 + (point + np.quantile(e, 0.10)) / 100),
                         "price_hi80": price * (1 + (point + np.quantile(e, 0.90)) / 100),
                         "n_errors": len(e), "end_of_april": m == "2027-04",
                         "interval_note": "условный: ошибок меньше 24" if len(e) < MIN_ERRORS else ""})
        # сравнение роста розничной цены и ИПЦ товара
        p = g.price_kzt
        rg = (p / p.shift(1) - 1) * 100
        rg[g.break_before] = np.nan                                   # рост через методический разрыв не считаем
        c = cpi[f"{item}_almaty"]
        c.index = c.index.strftime("%Y-%m")
        both = pd.DataFrame({"retail": rg, "cpi": c}).loc[COMPARE_FROM:].dropna()
        cmp_rows.append({"item": item, "item_ru": ITEMS_RU[item], "retail_item": name, "n_months": len(both),
                         "excluded_break_months": ", ".join(g.index[g.break_before & (g.index >= COMPARE_FROM)]),
                         "corr": both.retail.corr(both.cpi), "mean_diff_pp": (both.retail - both.cpi).mean(),
                         "mean_abs_diff_pp": (both.retail - both.cpi).abs().mean(),
                         "cum_retail_pct": cum(both.retail), "cum_cpi_pct": cum(both.cpi)})
    out = pd.DataFrame(rows)
    out.round(3).to_csv(OUT / "prices_tenge.csv", index=False)
    cmp_ = pd.DataFrame(cmp_rows)
    cmp_.round(3).to_csv(OUT / "prices_vs_cpi.csv", index=False)
    pd.set_option("display.width", 200)
    print("OK: outputs/prices_tenge.csv, outputs/prices_vs_cpi.csv")
    a = out[out.end_of_april]
    print(a[["item", "unit", "price_month", "price_now", "cum_growth_pct", "price_point", "price_lo80", "price_hi80",
             "n_errors"]].round(1).to_string(index=False))
    print("\nРост розничной цены против ИПЦ товара, 2021-01 … 2026-10 (без месяцев разрыва):")
    print(cmp_.drop(columns=["item_ru", "retail_item"]).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
