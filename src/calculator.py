"""
Шаг 7 (этап 2). Калькулятор закупки 4 овощей стабфондом (картофель, лук, морковь, капуста).

Объём, т = население × потребление_кг_год / 12 × 3 × доля_покрытия × коэффициент / 1000
  население, доля покрытия — data/processed/calc_inputs.csv; потребление — data/processed/per_capita_for_calc.csv
  (calc_inputs.csv потребления не содержит); коэффициент = 1 (см. ниже).
Экономия на кг закупленного = (1 − потери) × цена весной − цена закупки − хранение_₸/кг/мес × месяцев_хранения
  (продаётся объём × (1 − потери); хранится и оплачивается весь закупленный объём)
  потери — data/processed/veg_loss_rates.csv (по одному значению на овощ, диапазона в файле нет)
Точки безубыточности по хранению (главный результат):
  S*    — хранение, ₸/кг/мес, при котором МЕДИАНА экономии = 0:  ((1 − потери) × q50(цена весной) − цена закупки) / мес
  S*_10 — при котором 10-й процентиль экономии = 0 (экономия ≥ 0 в 9 из 10 случаев): то же с q10
  (хранение входит линейно, поэтому формулы точные; отрицательное S — не окупается даже при бесплатном хранении)
  цена закупки  = цена сейчас × (1 − скидка)                         (цена сейчас — outputs/prices_tenge.csv, 2026-10)
  цена весной   = цена сейчас × (1 + (прогноз + e) / 100)           (конец апреля 2027)
  прогноз — накопленный рост ar1_seasonal от месяца цены до апреля (шаг 2), e — ошибки той же величины в прогнозах
  из октября того же rolling-origin бэктеста (12 значений < 24 → «условно»).
  Отличие от формулировки задания «цена весной = цена закупки × (1 + прогноз + e)»: рыночная цена весной не зависит
  от нашей скидки, поэтому считаем её от цены сейчас; при скидке 0 (по умолчанию) формулы совпадают.
Экономия, млн ₸ = объём × экономия на кг; итог — медиана, 10-й и 90-й процентиль (линейная интерполяция, как
numpy.quantile); риск убытка — k из 12 прошлых сезонов (число e, при которых экономия < 0).

Параметры по умолчанию и их статус:
  доля покрытия 0,30 — Приказ № 280, п. 13-10 («не менее 30%»), сверено с текстом 29.11.2026 (prikaz_280_notes.md);
  скидка 0 — отдельный параметр; в Приказе № 280, п. 18 — удержание розничных цен на ≥ 10% ниже официальных через
    предельную надбавку (это не скидка при закупке), сверено 29.11.2026;
  хранение — не установлено: по умолчанию 0; сценарий «условно» 10 ₸/кг/мес — пример, не оценка;
  месяцев хранения 6 (октябрь → конец апреля) — наше допущение о сроке;
  коэффициент 1 — «1,25» как множитель калькулятора в репозитории не описан (не установлено); единственное 1,25 —
    коэффициент Алматы/РК по «овощам всего» (D10), он уже внутри потребления лука, капусты, моркови.

Выход: outputs/calculator_inputs.csv, outputs/calculator_results.csv
Запуск: python src/calculator.py   (после src/prices_tenge.py)
AI-assisted: see AI_USE entry A30; reviewed and tested by [имена].
"""

from pathlib import Path

import numpy as np
import pandas as pd

from items import ITEMS_RU
from prices_tenge import october_cum_errors

CALC = Path("data/processed/calc_inputs.csv")
PERCAP = Path("data/processed/per_capita_for_calc.csv")
LOSS = Path("data/processed/veg_loss_rates.csv")
LOSS_SLIDER_MAX = 0.30          # предел ползунка на сайте, НЕ документированная верхняя граница потерь
OUT = Path("outputs")
VEG = ["potato", "onion", "carrot", "cabbage"]
MIN_ERRORS = 24
DEFAULTS = {"share": None, "discount": 0.0, "storage_kzt_kg_month": 0.0, "storage_months": 6, "coef": 1.0}
SCENARIOS = {"default": {}, "storage_example_conditional": {"storage_kzt_kg_month": 10.0}}


def inputs():
    c = pd.read_csv(CALC).set_index("parameter")
    pc = pd.read_csv(PERCAP).set_index("crop")
    loss = pd.read_csv(LOSS).set_index("crop")
    pr = pd.read_csv(OUT / "prices_tenge.csv")
    detail = pd.read_csv(OUT / "items_backtest_detail.csv", parse_dates=["origin", "month"])
    rows = []
    for v in VEG:
        a = pr[(pr["item"] == v) & pr.end_of_april].iloc[0]
        e = october_cum_errors(detail, v, int(a.h))
        rows.append({"item": v, "item_ru": ITEMS_RU[v], "population": int(c.loc["population_almaty", "value"]),
                     "population_date": c.loc["population_almaty", "date"],
                     "population_source": c.loc["population_almaty", "source"],
                     "kg_per_year": float(pc.loc[v, "kg_per_year"]), "kg_status": pc.loc[v, "status"],
                     "kg_source": f"per_capita_for_calc.csv: {pc.loc[v, 'method']}",
                     "share_default": float(c.loc["share_min", "value"]),
                     "share_source": "Приказ МСХ № 280, п. 13-10 — «не менее 30%»; сверено с текстом 29.11.2026",
                     "discount_default": DEFAULTS["discount"],
                     "discount_note": "Приказ № 280, п. 18: удержание розничных цен на ≥10% ниже официальных через "
                                      "предельную надбавку — не скидка при закупке; сверено 29.11.2026",
                     "storage_default": DEFAULTS["storage_kzt_kg_month"], "storage_status": "не установлено",
                     "storage_months": DEFAULTS["storage_months"], "storage_months_status": "допущение (октябрь → апрель)",
                     "coef": DEFAULTS["coef"], "coef_status": "1,25 как множитель калькулятора не описан — не установлено",
                     "loss_default": float(loss.loc[v, "loss_rate"]),
                     "loss_status": "опубликовано (ФАО/МСХ)" if loss.loc[v, "status"] == "published" else "наше допущение",
                     "loss_source": f"veg_loss_rates.csv: {loss.loc[v, 'source']} ({loss.loc[v, 'status']}) — "
                                    f"{loss.loc[v, 'comment']}; диапазона в файле нет",
                     "price_now": a.price_now, "price_month": a.price_month, "growth_to_april_pct": a.cum_growth_pct,
                     "errors_pct": ";".join(f"{x:.6f}" for x in e), "n_errors": len(e),
                     "errors_note": "условно: ошибок меньше 24" if len(e) < MIN_ERRORS else ""})
    return pd.DataFrame(rows)


def compute(r, share=None, discount=0.0, storage_kzt_kg_month=0.0, storage_months=6, coef=1.0, loss=None):
    """Та же формула, что calcVeg в site/app.js (проверка: tests/check_calculator.py)."""
    share = r.share_default if share is None else share
    loss = r.loss_default if loss is None else loss
    vol_t = r.population * r.kg_per_year / 12 * 3 * share * coef / 1000
    buy = r.price_now * (1 - discount)
    e = np.array([float(x) for x in r.errors_pct.split(";")])
    spring = r.price_now * (1 + (r.growth_to_april_pct + e) / 100)
    save_kg = (1 - loss) * spring - buy - storage_kzt_kg_month * storage_months
    save_mln = vol_t * 1000 * save_kg / 1e6
    s_star = ((1 - loss) * np.quantile(spring, 0.5) - buy) / storage_months
    s_star10 = ((1 - loss) * np.quantile(spring, 0.10) - buy) / storage_months
    return {"volume_t": vol_t, "sold_t": vol_t * (1 - loss), "loss": loss, "purchase_mln": vol_t * 1000 * buy / 1e6,
            "s_star": s_star, "s_star10": s_star10,
            "saving_median_mln": np.quantile(save_mln, 0.5), "saving_p10_mln": np.quantile(save_mln, 0.10),
            "saving_p90_mln": np.quantile(save_mln, 0.90), "k_loss": int((save_mln < 0).sum()), "n_errors": len(e)}


def main():
    inp = inputs()
    inp.to_csv(OUT / "calculator_inputs.csv", index=False)
    rows = []
    for sc, kw in SCENARIOS.items():
        for r in inp.itertuples():
            res = compute(r, **kw)
            rows.append({"scenario": sc, "item": r.item, "item_ru": r.item_ru, "share": r.share_default,
                         "discount": kw.get("discount", DEFAULTS["discount"]),
                         "storage_kzt_kg_month": kw.get("storage_kzt_kg_month", DEFAULTS["storage_kzt_kg_month"]),
                         "storage_months": DEFAULTS["storage_months"], **res,
                         "note": ("условно: " if res["n_errors"] < MIN_ERRORS else "") +
                                 ("ошибок меньше 24" if res["n_errors"] < MIN_ERRORS else "") +
                                 ("; хранение 10 ₸/кг/мес — пример, не оценка" if sc != "default" else "")})
    res = pd.DataFrame(rows)
    res.round(4).to_csv(OUT / "calculator_results.csv", index=False)
    pd.set_option("display.width", 200)
    print("OK: outputs/calculator_inputs.csv, outputs/calculator_results.csv")
    print(inp[["item", "population", "kg_per_year", "share_default", "loss_default", "price_now", "growth_to_april_pct", "n_errors"]]
          .round(2).to_string(index=False))
    print(res.drop(columns=["item_ru", "note"]).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
