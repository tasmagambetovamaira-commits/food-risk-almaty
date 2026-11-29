"""
Шаг 8, часть A. Сценарий девальвации тенге для сезона январь–апрель 2027 (продукты, г. Алматы).

Коэффициент переноса β — только из docs/sources/nbk_erpt_notes.md (НБРК, Сейдазов, ЭИ № 2024-12, табл. 1:
EN стр. 11 (10), RU стр. 12): продовольственные товары, вся выборка 2011–2024m10 — рубль 0,09, доллар 0,08 п.п.
на 1% обесценения тенге, накопленно за 12 месяцев. Центр 0,085 (наше среднее, как в конспекте), границы 0,08–0,09.
Широкий диапазон для справки — та же таблица 1 по подвыборкам: 0,07 (рубль, 2011–2015) … 0,13 (доллар, 2011–2015).

Сезон: прогноз ar1_seasonal январь–апрель 2027 из октября 2026 (точка 4,21) + β·X, X = 0 … 30% с шагом 5.
80% интервал = сдвинутый интервал прогноза (точка + 10-й / 90-й процентиль прошлых ошибок сезона из октября, D1);
неопределённость β — отдельно (точка при β = 0,08 и 0,09).
Критическая девальвация: X* — точка = 4,88; X*_q75 — квантиль 0,75 = 4,88 (D1).

Допущения (явно): линейность (эффект пропорционален X, крупные шоки могут вести себя иначе); весь накопленный за
12 месяцев перенос приходится на сезон январь–апрель (в статье — первые отклики на 2-й месяц, максимум на 2–3,
затухание к 6-му; помесячных чисел нет), т. е. это скорее верхняя оценка для сезона; β оценён для ИПЦ продуктов
по РК, а не по Алматы; валюты — USD и RUB по отдельности, эффективного курса в статье нет; асимметрия
(укрепление действует слабее) не учитывается. Для отдельных товаров сценарий не считаем — товарных
коэффициентов в статье нет.

Выход: outputs/scenario_fx.csv
Запуск: python src/scenarios.py
AI-assisted: see AI_USE entry A31; reviewed and tested by [имена].
"""

from pathlib import Path

import numpy as np
import pandas as pd

import models
from benchmarks import cumulative

DATA = Path("data/processed/monthly.csv")
OUT = Path("outputs")
THRESHOLD = 4.88
BETA = {"center": 0.085, "low": 0.08, "high": 0.09}
BETA_WIDE = {"low": 0.07, "high": 0.13}
SOURCE = ("НБРК, Сейдазов Б., ЭИ № 2024-12, табл. 1 (EN стр. 11 (10), RU стр. 12): продовольственные товары, "
          "2011–2024m10 — RUB 0,09, USD 0,08 п.п. на 1% за 12 мес.; docs/sources/nbk_erpt_notes.md")


def season_base():
    df = models.add_driver_growth(pd.read_csv(DATA, index_col="month", parse_dates=True))
    models.TARGET = "food_almaty"
    origin = df.index.max()
    fc = models.ar1_seasonal(df, origin, 6)
    point = cumulative(fc["2027-01":"2027-04"])
    e = pd.read_csv(OUT / "model_backtest_decision_oct.csv").query("model == 'ar1_seasonal'").error
    return point, {q: np.quantile(e, q) for q in (0.10, 0.75, 0.90)}, len(e)


def main():
    point, eq, n = season_base()
    rows = []
    for x in range(0, 31, 5):
        b = BETA["center"]
        rows.append({"devaluation_pct": x, "beta": b, "point": point + b * x,
                     "lo80": point + eq[0.10] + b * x, "hi80": point + eq[0.90] + b * x,
                     "q75": point + eq[0.75] + b * x,
                     "point_beta_low": point + BETA["low"] * x, "point_beta_high": point + BETA["high"] * x,
                     "point_beta_wide_low": point + BETA_WIDE["low"] * x, "point_beta_wide_high": point + BETA_WIDE["high"] * x,
                     "signal_point": point + b * x > THRESHOLD, "signal_q75": point + eq[0.75] + b * x > THRESHOLD,
                     "n_season_errors": n})
    t = pd.DataFrame(rows)
    gap_p, gap_q = THRESHOLD - point, THRESHOLD - (point + eq[0.75])
    crit = {k: gap_p / b for k, b in {**BETA, **{"wide_" + k: v for k, v in BETA_WIDE.items()}}.items()}
    crit_q = {k: gap_q / b for k, b in BETA.items()}
    t["x_star_center"], t["x_star_beta_low"], t["x_star_beta_high"] = crit["center"], crit["low"], crit["high"]
    t["x_star_wide_low_beta"], t["x_star_wide_high_beta"] = crit["wide_low"], crit["wide_high"]
    t["x_star_q75"] = crit_q["center"]
    t["source"] = SOURCE
    t.round(3).to_csv(OUT / "scenario_fx.csv", index=False)
    print("OK: outputs/scenario_fx.csv")
    print(f"База: точка {point:.2f}, q75 {point + eq[0.75]:.2f}, 80% [{point + eq[0.10]:.2f}; {point + eq[0.90]:.2f}] "
          f"(ошибок {n}); порог {THRESHOLD}")
    print(t[["devaluation_pct", "point", "lo80", "hi80", "q75", "point_beta_low", "point_beta_high", "signal_point",
             "signal_q75"]].round(2).to_string(index=False))
    print(f"X* (точка = 4,88): {crit['center']:.1f}% при β = 0,085 (β 0,09 → {crit['high']:.1f}%, β 0,08 → {crit['low']:.1f}%; "
          f"широко β 0,13 → {crit['wide_high']:.1f}%, β 0,07 → {crit['wide_low']:.1f}%)")
    print(f"X*_q75 (q75 = 4,88): {crit_q['center']:.1f}% — q75 уже выше порога без девальвации"
          if gap_q < 0 else f"X*_q75: {crit_q['center']:.1f}%")


if __name__ == "__main__":
    main()
