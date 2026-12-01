"""
Шаг 17. Собирает model/artifact.json — ЕДИНСТВЕННЫЙ файл, который читает сайт.

Правило брифа (раздел 4): estimation отделено от serving.
Код оценки (src/) пишет артефакт; сайт (site/) только читает его и ничего не считает,
кроме интерактивного сценария (та же формула AR(1) с коэффициентами из артефакта).

Источники внутри артефакта (каждое число трассируется):
  data/processed/monthly.csv              -> ряд, сезонный профиль
  outputs/eda_summary.csv                 -> рост товаров за январь–апрель
  outputs/jan_apr_by_year.csv             -> сезоны по годам
  outputs/model_backtest_monthly_summary.csv, outputs/backtest_monthly_summary.csv -> качество
  outputs/model_backtest_decision_*.csv   -> решения в прошлом
  prereg/reality_check_forecast.csv       -> замороженный прогноз
  оценка ar1_seasonal на всей выборке     -> коэффициенты для сценария

Запуск: python src/export_artifact.py
AI-assisted: see AI_USE entry A14; reviewed and tested by Майра, Айтуар.
"""

import json
import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import models
from benchmarks import cumulative
from models import add_driver_growth, ar1_seasonal, fit_summary

DATA = Path("data/processed/monthly.csv")
OUTD = Path("outputs")
OUT = Path("model/artifact.json")

THRESHOLD = 4.88      # 75-й процентиль сезонов январь–апрель (пререгистрация §5)
MEDIAN = 3.96
ITEMS = {"cabbage": "Капуста", "potato": "Картофель", "onion": "Лук", "carrot": "Морковь",
         "sugar": "Сахар", "eggs": "Яйца", "flour": "Мука", "beef": "Говядина",
         "chicken": "Окорочка", "milk": "Молочные", "oil": "Подсолн. масло"}


def r(x, n=2):
    return None if pd.isna(x) else round(float(x), n)


def item_forecasts():
    files = [OUTD / f for f in ("items_season_2027.csv", "items_quality_summary.csv", "items_forecast.csv")]
    if not all(f.exists() for f in files):
        print("нет outputs/items_*.csv — раздел item_forecasts пропущен (сначала python src/items.py)")
        return []
    s27 = pd.read_csv(files[0]).query("model == 'ar1_seasonal'").set_index("item")
    q = pd.read_csv(files[1]).set_index("item")
    fcs = pd.read_csv(files[2]).query("model == 'ar1_seasonal'")
    # Шаг 3 (отклонение D3): комбинация combo_mean — отдельным полем, существующие поля не меняются
    cf, cc = OUTD / "combo_season_2027.csv", OUTD / "combo_comparison.csv"
    combo27 = pd.read_csv(cf).query("model == 'combo_mean'").set_index("series") if cf.exists() else None
    cmp1 = pd.read_csv(cc).query("h == 1").set_index("series") if cc.exists() else None
    out = []
    for item, r in s27.iterrows():
        path = fcs[fcs["item"] == item]
        out.append({"item": item, "item_ru": r.item_ru, "janapr_point": r_(r.janapr_point),
                    "janapr_lo80": r_(r.janapr_lo80), "janapr_hi80": r_(r.janapr_hi80), "janapr_q75": r_(r.janapr_q75),
                    "threshold_item": r_(r.threshold_item), "signal_q75": bool(r.signal_q75),
                    "peak_month_forecast": int(r.peak_month_forecast), "peak_month_hist_mode": int(r.peak_month_hist_mode),
                    "peak_month_hist_share": r_(r.peak_month_hist_share), "mae_h1": r_(q.loc[item, "MAE"], 3),
                    "skill_vs_naive": r_(q.loc[item, "skill_vs_naive"], 3), "beats_naive": q.loc[item, "beats_naive"] == "да",
                    "forecast_path": [{"month": x.month, "point": r_(x.point), "lo80": r_(x.lo80), "hi80": r_(x.hi80)}
                                      for x in path.itertuples()]})
        if combo27 is not None and cmp1 is not None:
            c, k = combo27.loc[item], cmp1.loc[item]
            out[-1]["combo"] = {"janapr_point": r_(c.janapr_point), "janapr_q75": r_(c.janapr_q75),
                                "signal_q75": bool(c.signal_q75), "loss_h1": r_(k.loss_combo, 3),
                                "combo_vs_ar1_pct": r_(k.combo_vs_ar1_pct, 1), "dm_pvalue": r_(k.dm_pvalue, 3)}
    return out


def ifpa_sections():
    """Шаг 4 (отклонение D4): светофор аномалий FAO IFPA — описательный, на модель и решение не влияет."""
    lf, sf = OUTD / "ifpa_latest.csv", OUTD / "ifpa_signal_summary.csv"
    if not (lf.exists() and sf.exists()):
        print("нет outputs/ifpa_*.csv — разделы ifpa_latest, ifpa_signal пропущены (сначала python src/ifpa.py)")
        return {}
    lat = pd.read_csv(lf)
    latest = [{"series": x.series, "series_ru": x.series_ru, "month": x.month, "ifpa": r_(x.ifpa, 2), "color": x.color,
               "cqgr_pct": r_(x.cqgr_pct, 2), "norm_cqgr_pct": r_(x.norm_cqgr_pct, 2), "comment": x.comment}
              for x in lat.itertuples()]
    sm = pd.read_csv(sf)
    signal = [{k: (v.item() if hasattr(v, "item") else v) for k, v in row.items()} for row in sm.to_dict("records")]
    return {"ifpa_latest": latest, "ifpa_signal": signal}


def step8_sections():
    """Шаг 8: сценарий курса (D23), урожай (D22), города (D23)."""
    py = lambda v: None if (isinstance(v, float) and np.isnan(v)) else (v.item() if hasattr(v, "item") else v)
    rec = lambda d: [{k: py(v) for k, v in row.items()} for row in d.to_dict("records")]
    out = {}
    f = OUTD / "scenario_fx.csv"
    if f.exists():
        t = pd.read_csv(f)
        x = t.iloc[0]
        out["scenarios"] = {
            "beta": {"center": 0.085, "low": 0.08, "high": 0.09, "wide_low": 0.07, "wide_high": 0.13},
            "source": x.source, "threshold": 4.88,
            "x_star": {"center": r_(x.x_star_center, 1), "beta_high": r_(x.x_star_beta_high, 1),
                       "beta_low": r_(x.x_star_beta_low, 1), "wide_high_beta": r_(x.x_star_wide_high_beta, 1),
                       "wide_low_beta": r_(x.x_star_wide_low_beta, 1)},
            "x_star_q75": None, "x_star_q75_note": "квантиль 0,75 выше порога уже без девальвации",
            "table": [{"devaluation_pct": int(r.devaluation_pct), "point": r_(r.point), "lo80": r_(r.lo80), "hi80": r_(r.hi80),
                       "q75": r_(r.q75), "point_beta_low": r_(r.point_beta_low), "point_beta_high": r_(r.point_beta_high)}
                      for r in t.itertuples()],
            "assumptions": ["линейный эффект", "весь накопленный за 12 месяцев перенос относится к сезону январь–апрель "
                            "(в статье максимум на 2–3 месяц, затухание к 6-му) — скорее верхняя оценка",
                            "β — для ИПЦ продуктов по РК, не по Алматы", "валюты USD и RUB по отдельности, эффективного курса нет",
                            "для отдельных товаров не считается — товарных коэффициентов в статье нет"]}
    hs, hv, h26 = OUTD / "harvest_signal.csv", OUTD / "harvest_vintages.csv", OUTD / "harvest_2026.csv"
    if hs.exists() and hv.exists() and h26.exists():
        s = pd.read_csv(hs)
        s = s[s.moment == "feb"][["item", "item_ru", "useful_by_rule", "main_n_eval", "main_b_last", "main_b_p_last",
                                  "main_mae_ar1", "main_mae_harvest", "no2023_n_eval", "no2023_b_last", "no2023_mae_ar1",
                                  "no2023_mae_harvest"]].round(3)
        v = pd.read_csv(hv)
        v = v[v.status == "forecast"].dropna(subset=["error_pct"])[["crop", "year", "published", "moa_t", "bns_final_t", "error_pct"]].round(1)
        out["harvest"] = {"rule": "D22: полезен, если b < 0 и MAE ниже ar1 в обоих вариантах; момент feb", "items": rec(s),
                          "moa_forecast_errors": rec(v), "y2026": rec(pd.read_csv(h26).round(3))}
    cs, cb, cv = OUTD / "cities_seasons.csv", OUTD / "cities_backtest.csv", OUTD / "cities_veg_prices.csv"
    if cs.exists() and cb.exists() and cv.exists():
        st = pd.read_csv(cs)
        w = st.pivot(index="season", columns="city", values="janapr_growth")
        vp = pd.read_csv(cv)[["city", "month", "potato", "onion", "carrot", "cabbage", "sum_4veg_kzt", "rank_sum"]]
        out["cities"] = {"seasons": [{"season": int(y), **{c: r_(w.loc[y, c]) for c in w.columns}} for y in w.index],
                         "corr": {f"{a}_{b}": r_(w[[a, b]].dropna().corr().iloc[0, 1]) for a, b in
                                  [("almaty", "astana"), ("almaty", "shymkent"), ("astana", "shymkent")]},
                         "corr_calm": {f"{a}_{b}": r_(w.drop([2015, 2016, 2022], errors="ignore")[[a, b]].dropna().corr().iloc[0, 1])
                                       for a, b in [("almaty", "astana"), ("almaty", "shymkent"), ("astana", "shymkent")]},
                         "backtest": rec(pd.read_csv(cb).round(3)), "veg_prices": rec(vp)}
    return out


def prices_calculator_sections():
    """Шаг 7: цены в тенге и входные данные калькулятора (пересчёт — в браузере, calcVeg в site/app.js)."""
    pf, cf, inf = OUTD / "prices_tenge.csv", OUTD / "prices_vs_cpi.csv", OUTD / "calculator_inputs.csv"
    if not all(f.exists() for f in (pf, cf, inf)):
        print("нет outputs/prices_tenge.csv / calculator_inputs.csv — разделы prices_tenge, calculator пропущены")
        return {}
    pr, cmp_ = pd.read_csv(pf), pd.read_csv(cf).set_index("item")
    prices = []
    for item, g in pr.groupby("item", sort=False):
        g = g.sort_values("month")
        prices.append({"item": item, "item_ru": g.item_ru.iloc[0], "retail_item": g.retail_item.iloc[0],
                       "unit": g.unit.iloc[0], "price_month": g.price_month.iloc[0], "price_now": r_(g.price_now.iloc[0], 0),
                       "path": [{"month": x.month, "point": r_(x.price_point, 1), "lo80": r_(x.price_lo80, 1),
                                 "hi80": r_(x.price_hi80, 1)} for x in g.itertuples()],
                       "n_errors": int(g.n_errors.iloc[0]), "note": g.interval_note.iloc[0] if isinstance(g.interval_note.iloc[0], str) else "",
                       "retail_vs_cpi_corr": r_(cmp_.loc[item, "corr"], 2),
                       "retail_vs_cpi_mean_abs_diff_pp": r_(cmp_.loc[item, "mean_abs_diff_pp"], 2),
                       # ledger/data_audit.md 2.20: рост розничной цены расходится с ИПЦ — говядина и молоко
                       "retail_diverges": item in ("beef", "milk")})
    inp = pd.read_csv(inf)
    veg = [{"item": x.item, "item_ru": x.item_ru, "population": int(x.population), "kg_per_year": float(x.kg_per_year),
            "kg_status": x.kg_status, "loss_default": float(x.loss_default), "loss_status": x.loss_status,
            "loss_source": x.loss_source,
            "price_now": float(x.price_now), "price_month": x.price_month,
            "growth_to_april_pct": float(x.growth_to_april_pct),
            "errors_pct": [float(e) for e in x.errors_pct.split(";")], "n_errors": int(x.n_errors)} for x in inp.itertuples()]
    x0 = inp.iloc[0]
    calc = {"veg": veg,
            "defaults": {"share": float(x0.share_default), "discount": float(x0.discount_default),
                         "storage_kzt_kg_month": float(x0.storage_default), "storage_months": int(x0.storage_months),
                         "coef": float(x0.coef), "loss_slider_max": 0.30},
            "sources": {"share": x0.share_source, "discount": x0.discount_note, "storage": x0.storage_status,
                        "storage_months": x0.storage_months_status, "coef": x0.coef_status,
                        "population": f"{x0.population_source}, на {x0.population_date}"},
            "note": "Условно: распределение экономии — по 12 прошлым ошибкам прогноза (меньше 24). "
                    "Не учитывает логистику, стоимость денег и влияние закупки на цену.",
            "vs_step5": "Проверка решений (страница «Ценность») сравнивает рост январь–апрель с порогом 4,88% — бывает ли весна дороже обычного. "
                        "Калькулятор сравнивает цену в конце апреля с ценой октября: сезонный рост за это время есть почти "
                        "всегда, поэтому окупаемость закупки решает стоимость хранения."}
    return {"prices_tenge": prices, "calculator": calc}


# Решение команды (29.11.2026, D19): пометка «низкая уверенность» — капуста, из-за широкого 80%-интервала наукаста
LOW_CONFIDENCE = {"cabbage": "широкий 80%-интервал"}


def nowcast_section():
    """Шаг 6 (отклонение D19): наукаст по недельным СЗПТ — справочно; замороженный прогноз не меняется."""
    files = [OUTD / f for f in ("nowcast_backtest.csv", "nowcast_ragged_edge.csv", "nowcast_latest.csv")]
    if not all(f.exists() for f in files):
        print("нет outputs/nowcast_*.csv — раздел nowcast пропущен (сначала python src/nowcast.py)")
        return {}
    bt = pd.read_csv(files[0])
    quality = []
    for m, g in bt.groupby("model", sort=False):
        quality.append({"model": m, "n": int(len(g)), "mae": r_(g.error.abs().mean(), 3),
                        "rmse": r_(float(np.sqrt((g.error ** 2).mean())), 3), "asym_loss": r_(g.loss.mean(), 3)})
    rr = pd.read_csv(files[1]).groupby(["model", "weeks"]).abs_error.mean().reset_index()
    lat = pd.read_csv(files[2])
    latest = [{"model": x.model, "chosen": bool(x.chosen), "month": x.month, "point": r_(x.point), "lo80": r_(x.lo80),
               "hi80": r_(x.hi80), "note": x.interval_note if isinstance(x.interval_note, str) else ""}
              for x in lat.itertuples()]
    ch = lat[lat.chosen].iloc[0]
    # Мосты по овощам (доработка D19, правило объявлено до расчёта): в items — только товары, где мост полезен по правилу
    vs, vl = OUTD / "nowcast_veg_summary.csv", OUTD / "nowcast_veg_latest.csv"
    items, not_useful = [], []
    if vs.exists() and vl.exists():
        s_, l_ = pd.read_csv(vs).set_index("item"), pd.read_csv(vl).set_index("item")
        for item, r in s_.iterrows():
            if not r.useful_by_rule:
                l = l_.loc[item]
                not_useful.append({"item": item, "item_ru": r.item_ru, "lb12_p": r_(r.lb12_p, 3),
                                   "reference_point": r_(l.point), "reference_lo80": r_(l.lo80), "reference_hi80": r_(l.hi80),
                                   "mae_bridge": r_(r.mae_bridge, 2), "mae_ar1": r_(r.mae_ar1, 2),
                                   "why": "не прошёл Ljung–Box(12) p > 0,05" if r.lb12_p <= 0.05 else "MAE не ниже ar1"})
                continue
            l = l_.loc[item]
            items.append({"item": item, "item_ru": r.item_ru, "month": l.month, "point": r_(l.point), "lo80": r_(l.lo80),
                          "hi80": r_(l.hi80), "note": l.interval_note, "b": r_(r.b, 3), "c": r_(r.c, 3),
                          "lb12_p": r_(r.lb12_p, 3), "mae_bridge": r_(r.mae_bridge, 2), "mae_ar1": r_(r.mae_ar1, 2),
                          "dm_abs_p": r_(r.dm_abs_p, 3), "n_oos": int(r.n_oos),
                          "low_confidence": LOW_CONFIDENCE.get(item)})
    return {"items": items, "items_not_useful": not_useful,
            "items_rule": "мост полезен, если Ljung–Box(12) p > 0,05 и MAE вне выборки ниже ar1 (объявлено до расчёта, D19)","basis": "10 товаров СЗПТ с тем же определением в обеих корзинах, равные веса (весов в данных нет)",
            "oos_months": "2026-01 … 2026-10 (10 месяцев — мало)", "chosen_model": ch.model,
            "weeks_used": ch.weeks_used, "last_week": ch.last_week,
            "quality_oos": quality,
            "ragged_edge_mae": [{"model": x.model, "weeks": str(x.weeks), "mae": r_(x.abs_error, 3)} for x in rr.itertuples()],
            "latest": latest,
            "note": "Наукаст справочный: на проверке 2026 он не точнее сезонной авторегрессии; замороженный прогноз 0,82% не меняется."}


def decision_value_section():
    """Шаг 5 (отклонение D18): ценность решений 2018–2026. Основной момент — nov (данные по октябрь).
    Главный эталон — «всегда закупать»; для каждого правила — разница потерь со «всегда» и «никогда»."""
    names = ("decision_value_food.csv", "decision_value_summary.csv", "value_curve.csv", "decision_value_best_rule.csv")
    files = [OUTD / f for f in names]
    if not all(f.exists() for f in files):
        print("нет outputs/decision_value_*.csv — раздел decision_value пропущен (сначала python src/decision_value.py)")
        return {}
    keep = ["moment", "threshold_variant", "rule", "n", "bad", "s", "hits", "misses", "false_alarms", "correct_no",
            "loss", "loss_minus_always", "loss_minus_never"]
    py = lambda v: v.item() if hasattr(v, "item") else v
    rec = lambda d, cols: [{k: py(v) for k, v in row.items()} for row in d[cols].to_dict("records")]
    food = pd.read_csv(files[0])
    summ = pd.read_csv(files[1])
    # В артефакте — только food и итог по 12 рядам (ALL), моменты nov и feb; полная кривая — outputs/value_curve.csv
    vc = pd.read_csv(files[2]).query("threshold_variant == 'T_excl' and series in ['food', 'ALL'] "
                                     "and moment in ['nov', 'feb'] and rule in ['R0', 'R1', 'R2', 'R2_opt']")
    # компактно: общий список α и массив V для каждой кривой (точность та же)
    alphas = sorted(vc.alpha.round(2).unique().tolist())
    curve = {"alphas": alphas,
             "curves": [{"series": k[0], "moment": k[1], "rule": k[2],
                         "V": [r_(v, 3) for v in g.sort_values("alpha").V]}
                        for k, g in vc.groupby(["series", "moment", "rule"], sort=False)]}
    best = pd.read_csv(files[3])
    return {"seasons": "2018–2026", "main_moment": "nov", "reference_rule": "always",
            "loss_under": 3, "loss_over": 1, "alpha": 0.25,
            "alpha_note": "α = C/L = 0,25 соответствует потере 3:1. Если частота дорогих весен s больше α, без прогноза "
                          "рационально закупать всегда; поэтому главный эталон — «всегда закупать», а не «никогда».",
            "moments": {"nov": "ноябрь, данные по октябрь (горизонт 3–6) — основной, как замороженный прогноз",
                        "oct_early": "октябрь, данные по сентябрь (горизонт 4–7) — проверка устойчивости",
                        "jan": "январь, данные по декабрь (горизонт 1–4)",
                        "feb": "февраль, данные по январь (известный январь + горизонт 1–3), prereg §5 и D1"},
            "rules": {"R0": "как в прошлом году", "R1": "точечный прогноз > порога", "R2": "квантиль 0,75 > порога (D1)",
                      "always": "всегда закупать", "never": "никогда не закупать"},
            "thresholds": {"T_excl": "без шоковых лет 2015, 2016, 2022 — основной (prereg, D2a)",
                           "T_all": "по всем прошлым веснам — проверка"},
            "food": rec(food, keep), "all_series": rec(summ, keep),
            "best_rule_nov": rec(best, ["series", "series_ru", "threshold_variant", "best_rules", "best_loss", "s", "bad", "n"]),
            "value_curve": curve}


def r_(x, n=2):
    return None if pd.isna(x) else round(float(x), n)


# ---------------------------------------------------------------- шаг 10: Reality Check (D25)
RC_TAG = "nov2026"     # только настоящий разбор; репетиция (outputs/reality_check_dryrun_*) на сайт не попадает


def reality_check_section():
    """Раздел Reality Check: пока факта нет — ожидаемая дата публикации из календаря БНС; после
    src/reality_check_run.py — факт, ошибка, попадание в интервал, ранг и версия прогноза сезона после факта."""
    cal = pd.read_csv("docs/sources/bns_release_calendar.csv").query("reporting_month == '2026-11'").iloc[0]
    out = {"month": str(cal.reporting_month), "protocol": "prereg/reality_check_protocol.md", "actual": None,
           "expected": {"date": cal.release_date, "release": cal.release, "basis": cal.reporting_month_basis,
                        "url": cal.url, "checked": cal.checked}}
    f = Path(f"outputs/reality_check_{RC_TAG}.csv")
    if not f.exists():
        return out
    t = pd.read_csv(f)
    summ = json.loads(Path(f"outputs/reality_check_{RC_TAG}_summary.json").read_text(encoding="utf-8"))
    sv = pd.read_csv(f"outputs/reality_check_{RC_TAG}_season.csv")
    num = ["point", "lo80", "hi80", "fact", "error", "loss"]
    out["actual"] = {"almaty": summ["facts"].get("food_almaty"), "rk": summ["facts"].get("food_rk")}
    out["rows"] = [{**{k: row[k] for k in ["block", "series", "series_ru", "region", "model", "role"] if pd.notna(row[k])},
                    **{k: r(row[k]) for k in num}, "hit": bool(row["hit"]), "ranked": bool(row["ranked"]),
                    "useful": None if pd.isna(row["useful_by_rule"]) else bool(row["useful_by_rule"]),
                    "rank_abs": r(row["rank_abs"], 0), "rank_loss": r(row["rank_loss"], 0), "rank_ref": r(row["rank_ref"], 0)}
                   for row in t.to_dict("records")]
    out["season"] = [{"version": v.version, "data_through": v.data_through, "point": r(v.point), "q75": r(v.q75),
                      "threshold": r(v.threshold), "above": bool(v.above_threshold_q75)} for v in sv.itertuples()]
    out.update(run_date=summ["run_date"], revisions=summ["revisions"], triggers=summ["triggers"], fx=summ["fx"],
               postmortem="prereg/reality_check_postmortem.md")
    return out


# ---------------------------------------------------------------- шаг 9: данные сайта по страницам (D24)
FROZEN_DATE = "2026-11-27"        # дата заморозки прогноза на ноябрь 2026 (prereg/prereg.md, §2)
SITE_DATA = Path("site/data")
# Каждая страница грузит core + свой раздел; model/artifact.json остаётся полным (для проверок и скачивания).
PAGE_KEYS = {
    "core": ["meta", "decision", "seasons", "profile", "items", "items_def", "forecast", "model", "season_errors", "prereg", "headline"],
    "forecast": ["quality_h1", "nowcast", "scenarios", "models_compare", "season_path", "reality_check"],
    "products": ["item_forecasts", "ifpa_latest", "prices_tenge", "harvest", "nowcast", "products_extra"],
    "calculator": ["calculator"],
    "value": ["decision_value", "cities", "ifpa_signal_brief"],
    "methods": ["quality_h1", "model", "sources", "decisions_index", "data_problems", "diagnostics", "backtest_info", "redteam"],
}


def headline(art):
    """Ключевые числа для главной: всё — из уже посчитанных разделов, без новых расчётов."""
    h = {}
    dv = art.get("decision_value")
    if dv:
        tot = {(x["moment"], x["threshold_variant"], x["rule"]): x for x in dv["all_series"]}
        for m in ("nov", "feb"):
            r2, al, nv = (tot[(m, "T_excl", k)]["loss"] for k in ("R2", "always", "never"))
            h[f"value_{m}"] = {"r2_loss": r2, "always_loss": al, "never_loss": nv,
                               "gain_vs_always_pct": r_((al - r2) / al * 100, 0),
                               "gain_vs_never_pct": r_((nv - r2) / nv * 100, 0), "n": tot[(m, "T_excl", "R2")]["n"],
                               "seasons": dv["seasons"]}
        f = {(x["moment"], x["threshold_variant"], x["rule"]): x for x in dv["food"]}
        h["value_food_nov"] = {k: f[("nov", "T_excl", k)]["loss"] for k in ("R2", "always", "never")}
    sc = art.get("scenarios")
    if sc:
        h["x_star"] = sc["x_star"]["center"]
    nc = art.get("nowcast")
    if nc:
        ch = next(x for x in nc["latest"] if x["chosen"])
        h["nowcast_basket"] = {"point": ch["point"], "lo80": ch["lo80"], "hi80": ch["hi80"], "month": ch["month"]}
    fz = next(x for x in art["prereg"] if x["region"] == "almaty" and x["model"] == "ar1_seasonal")
    h["frozen_nov"] = {"point": fz["nov2026_point"], "lo80": fz["nov2026_lo80"], "hi80": fz["nov2026_hi80"]}
    dvs = OUTD / "decision_value_seasons.csv"
    if dvs.exists():
        z = pd.read_csv(dvs)
        z = z[(z.series == "food") & (z.threshold_variant == "T_excl")]
        m22 = z[(z.moment == "feb") & (z.season == 2022)].iloc[0]
        h["miss_2022"] = {"forecast": r_(m22.point), "actual": r_(m22.actual), "moment": "feb",
                          "source": "outputs/decision_value_seasons.csv: food, feb, 2022"}
        e = z[(z.moment == "nov") & (z.season >= 2018)]
        h["food_bad"] = {"bad": int(e.bad.sum()), "n": int(len(e)), "seasons": f"{e.season.min()}–{e.season.max()}",
                         "years": [int(y) for y in e[e.bad].season],
                         "rule": "порог каждого года — по прошлым спокойным веснам (T_excl, D18)"}
    return h


def site_extras(art, fc):
    """Шаг 9, проход 2: выборки из уже посчитанных outputs/ для страниц (новых расчётов нет)."""
    out = {}
    cc = OUTD / "combo_comparison.csv"
    if cc.exists():
        c = pd.read_csv(cc).query("series == 'food'")
        out["models_compare"] = [{"h": int(x.h), "loss_ar1": r_(x.loss_ar1, 3), "loss_sarima": r_(x.loss_sarima, 3),
                                  "loss_ets": r_(x.loss_ets, 3), "loss_combo": r_(x.loss_combo, 3),
                                  "combo_vs_ar1_pct": r_(x.combo_vs_ar1_pct, 1), "dm_pvalue": r_(x.dm_pvalue, 3), "n": int(x.n)}
                                 for x in c.itertuples()]
    # накопленный рост январь–апрель по месяцам (точка модели) — путь к значению сезона
    path, acc = [], 1.0
    for m, v in fc.loc["2027-01":"2027-04"].items():
        acc *= 1 + v / 100
        path.append({"month": m.strftime("%Y-%m"), "cum_point": r_((acc - 1) * 100)})
    out["season_path"] = path
    br, cr = OUTD / "decision_value_best_rule.csv", OUTD / "calculator_results.csv"
    ex = {}
    if br.exists():
        b = pd.read_csv(br)
        ex["best_rule"] = [{"series": x.series, "threshold_variant": x.threshold_variant, "best_rules": x.best_rules,
                            "best_loss": int(x.best_loss), "bad": int(x.bad), "n": int(x.n)} for x in b.itertuples()]
    if cr.exists():
        k = pd.read_csv(cr).query("scenario == 'default'")
        ex["s_star"] = [{"item": x.item, "s_star": r_(x.s_star, 1), "s_star10": r_(x.s_star10, 1), "k_loss": int(x.k_loss),
                         "n_errors": int(x.n_errors), "loss": r_(x.loss, 2)} for x in k.itertuples()]
    out["products_extra"] = ex
    # Ценность: светофор как сигнал (шаг 4) — только итог по 12 рядам и продукты в целом
    if art.get("ifpa_signal"):
        keep = ["series", "series_ru", "seasons", "n_seasons", "bad_seasons", "ifpa_oct_hits", "ifpa_oct_false_alarms",
                "ifpa_oct_misses", "ifpa_oct_loss_3to1", "q75_loss_3to1", "never_loss_3to1"]
        out["ifpa_signal_brief"] = [{k: x[k] for k in keep} for x in art["ifpa_signal"] if x["series"] in ("ALL", "food")]
    # Методы: источники (ledger), решения и отклонения (docs/decisions_index.csv), проблемы данных (data_audit.md)
    led = pd.read_csv(Path("ledger/evidence_ledger.csv"))
    out["sources"] = [{"id": x.id, "series": x["ряд"], "source": x["источник"], "url": str(x["ссылка"]).split(" ; ")[0],
                       "downloaded": x["дата_выгрузки"]} for _, x in led.iterrows()]
    out["decisions_index"] = pd.read_csv(Path("docs/decisions_index.csv")).fillna("").to_dict("records")
    audit = Path("ledger/data_audit.md").read_text(encoding="utf-8")
    out["data_problems"] = [{"id": m.group(1).rstrip("."), "title": m.group(2).strip()}
                            for m in re.finditer(r"^### (2\.\d+\.?)\s+(.+)$", audit, flags=re.M)]
    rt = Path("redteam/self_redteam.md").read_text(encoding="utf-8")
    out["redteam"] = [{"id": m.group(1), "title": m.group(2).strip()}
                      for m in re.finditer(r"^\*\*([АБ]\d+)\.\s+(.+?)\*\*", rt, flags=re.M)]
    dg = OUTD / "diagnostics.csv"
    if dg.exists():
        d = pd.read_csv(dg)
        out["diagnostics"] = [{"model": x.model, "lb12_p": r_(x.lb12_p, 3), "passes_lb12": bool(x.passes_lb12),
                               "asym_loss_h1": r_(x.asym_loss_h1, 3)} for x in d.itertuples()]
    fz = next(x for x in art["prereg"] if x["region"] == "almaty" and x["model"] == "ar1_seasonal")
    out["backtest_info"] = {"first_origin": "2014-01", "horizon_months": 6, "n_origins_h1": fz["n_past_errors"],
                            "loss_under": 3, "loss_over": 1, "min_past_errors": 24}
    return out


def write_site_data(art):
    """site/data/<страница>.js: window.DATA дополняется разделами страницы (работает и с file://)."""
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    for page, keys in PAGE_KEYS.items():
        part = {k: art[k] for k in keys if k in art}
        (SITE_DATA / f"{page}.js").write_text(
            "window.DATA = Object.assign(window.DATA || {}, " + json.dumps(part, ensure_ascii=False) + ");\n",
            encoding="utf-8")
    old = Path("site/artifact.js")
    if old.exists():
        old.unlink()                          # единая копия заменена site/data/*.js (D24)


def main():
    df = add_driver_growth(pd.read_csv(DATA, index_col="month", parse_dates=True))
    models.TARGET = "food_almaty"
    origin = df.index.max()

    # 1. Сезоны январь–апрель по годам
    ja = pd.read_csv(OUTD / "jan_apr_by_year.csv", index_col=0)["janapr_growth_pct"]
    seasons = [{"year": int(y), "growth": r(v)} for y, v in ja.items()]

    # 2. Сезонный профиль: медиана роста по месяцам без шоковых лет (из шага 7, explore.py)
    eda = pd.read_csv(OUTD / "eda_summary.csv", index_col=0)["value"]
    profile = [{"month": k, "median": r(eda[f"seasonal_median_month_{k:02d}"])} for k in range(1, 13)]

    # 3. Товары: медианный накопленный рост январь–апрель без шоковых лет (из шага 7, explore.py)
    items = [{"item": label, "janapr_median": r(eda[f"janapr_median_{key}"])} for key, label in ITEMS.items()]
    items.sort(key=lambda d: -d["janapr_median"])

    # 4. Прогноз на 6 месяцев и коэффициенты для сценария
    fc = ar1_seasonal(df, origin, 6)
    fit = fit_summary(df)["ar1_seasonal"]
    m = [r(fit.params[f"m_{k}"], 6) for k in range(1, 13)]
    phi = r(fit.params["y_lag1"], 6)

    # 5. Качество (горизонт 1 месяц)
    a =pd.read_csv(OUTD / "model_backtest_monthly_summary.csv")
    b = pd.read_csv(OUTD / "backtest_monthly_summary.csv")
    allm = pd.concat([a, b[~b.model.isin(a.model)]])
    h1 = allm[allm.h == 1]
    quality = [{"model": row.model, "mae": r(row.MAE, 3), "asym_loss": r(row.asym_loss, 3),
                "coverage80": r(row.coverage80, 3)} for row in h1.itertuples()]

    # 6. Решения в прошлом (ar1_seasonal, обновление в январе)
    dec = pd.read_csv(OUTD / "model_backtest_decision_jan.csv")
    dec = dec[dec.model == "ar1_seasonal"]
    record = [{"season": int(d.season), "forecast": r(d.forecast), "actual": r(d.actual),
               "threshold": r(d.threshold), "signal": bool(d.signal), "bad": bool(d.bad_season)}
              for d in dec.itertuples()]

    # 6b. Ошибки прогноза сезона (факт − прогноз) для правила квантиля 0,75 (ответ на red-team А3).
    #     При потере 3:1 оптимальная оценка — квантиль 3/(3+1) = 0,75 распределения прогноза.
    #     Распределение берём эмпирически: прогноз + прошлые ошибки прогноза сезона из того же месяца.
    season_err = {}
    season_err_exact = {}    # без округления: из них считаются интервал и q75 сезона (иначе двойное округление, D24)
    rules = {}
    for when in ["oct", "jan"]:
        dd = pd.read_csv(OUTD / f"model_backtest_decision_{when}.csv").query("model == 'ar1_seasonal'").reset_index(drop=True)
        e = dd.actual - dd.forecast
        season_err[when] = {"n": int(len(e)), "q10": r(np.quantile(e, 0.10)), "q50": r(np.quantile(e, 0.50)),
                            "q75": r(np.quantile(e, 0.75)), "q90": r(np.quantile(e, 0.90)),
                            "share_under": r((e > 0).mean())}
        season_err_exact[when] = {q: float(np.quantile(e, q)) for q in (0.10, 0.75, 0.90)}
        # Бэктест двух правил решения; квантиль — только по ошибкам прошлых сезонов (без утечки)
        stats = {"point": [0, 0, 0], "q75": [0, 0, 0]}  # пойманы, ложные тревоги, пропуски
        for i, row in dd.iterrows():
            if i < 3:
                continue
            for rule in stats:
                add = np.quantile(e[:i], 0.75) if rule == "q75" else 0.0
                sig, bad = row.forecast + add > row.threshold, bool(row.bad_season)
                stats[rule][0] += sig and bad
                stats[rule][1] += sig and not bad
                stats[rule][2] += (not sig) and bad
        rules[when] = {k: {"hits": int(v[0]), "false": int(v[1]), "miss": int(v[2]),
                           "loss": int(3 * v[2] + v[1]), "seasons": int(len(dd) - 3)} for k, v in stats.items()}

    # 7. Пререгистрация
    rc = pd.read_csv("prereg/reality_check_forecast.csv")
    prereg = [{k: (r(v) if isinstance(v, float) else v) for k, v in row.items()} for row in rc.to_dict("records")]

    art = {
        "meta": {"built": date.today().isoformat(), "data_through": origin.strftime("%Y-%m"),
                 "target": "Рост цен на продовольственные товары, г. Алматы, % к предыдущему месяцу",
                 "source": "БНС АСПиР РК, «Талдау»; FAO; НБК"},
        "decision": {"threshold": THRESHOLD, "median": MEDIAN, "loss_under": 3, "loss_over": 1,
                     "janapr_forecast": r(cumulative(fc.loc["2027-01":"2027-04"])),
                     "signal": bool(cumulative(fc.loc["2027-01":"2027-04"]) > THRESHOLD)},
        "series": [{"month": i.strftime("%Y-%m"), "growth": r(v)} for i, v in df["food_almaty"].items()],
        "seasons": seasons, "profile": profile, "items": items,
        "forecast": [{"month": i.strftime("%Y-%m"), "point": r(v, 4)} for i, v in fc.items()],
        "model": {"name": "ar1_seasonal", "m": m, "phi": phi,
                  "last_growth": r(df["food_almaty"].iloc[-1]), "last_month": origin.month},
        "quality_h1": quality, "decision_record": record, "prereg": prereg,
        "season_errors": season_err, "decision_rules": rules,
    }
    # 8. Прогнозы по 11 товарам (src/items.py, отклонение D2): тот же метод, ar1_seasonal.
    #    Ключ "item_forecasts", а не "items": "items" уже занят медианами товаров для графика сайта.
    art["item_forecasts"] = item_forecasts()
    art.update(ifpa_sections())
    art.update(prices_calculator_sections())
    art.update(step8_sections())
    nc = nowcast_section()
    if nc:
        art["nowcast"] = nc
    dv = decision_value_section()
    if dv:
        art["decision_value"] = dv

    ja_point = cumulative(fc.loc["2027-01":"2027-04"])
    ex = season_err_exact["oct"]                     # точные квантили ошибок; округляем только сумму (D24)
    art["decision"]["janapr_q75"] = r(ja_point + ex[0.75])
    art["decision"]["janapr_lo80"] = r(ja_point + ex[0.10])
    art["decision"]["janapr_hi80"] = r(ja_point + ex[0.90])
    art["decision"]["signal_q75"] = bool(ja_point + ex[0.75] > THRESHOLD)
    # Точный порог (eda_summary: janapr_p75_calm) и точные сезоны — для сравнений «выше порога» на сайте
    art["decision"]["threshold_exact"] = r(eda["janapr_p75_calm"], 4)
    assert round(eda["janapr_p75_calm"], 2) == THRESHOLD, "порог 4,88 (prereg §5) не совпадает с eda_summary: janapr_p75_calm"
    art["decision"]["threshold_rule"] = ("75-й процентиль роста январь–апрель по всем спокойным сезонам 2011–2026 "
                                         "(без 2015, 2016, 2022) — правило prereg §5 / D2a; посчитан по всей истории")
    # jan_apr_by_year.csv округлён до 0,01 — точные сезоны считаем из месячного ряда monthly.csv
    exact = {x["year"]: cumulative(df["food_almaty"][f"{x['year']}-01":f"{x['year']}-04"]) for x in art["seasons"]}
    for x in art["seasons"]:
        x["growth_exact"] = r(exact[x["year"]], 4)
    art["items_def"] = ("медиана накопленного роста цен за январь–апрель по сезонам 2011–2026 без шоковых лет "
                        "2015, 2016, 2022 (outputs/eda_summary.csv, src/explore.py)")

    art["meta"]["frozen"] = FROZEN_DATE
    art.update(site_extras(art, fc))
    art["reality_check"] = reality_check_section()
    art["headline"] = headline(art)

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(art, ensure_ascii=False, indent=1), encoding="utf-8")
    write_site_data(art)

    # Проверки: артефакт согласован с пререгистрацией
    frozen = rc[(rc.region == "almaty") & (rc.model == "ar1_seasonal")].iloc[0]
    assert abs(fc.iloc[0] - frozen.nov2026_point) < 0.01 or origin.strftime("%Y-%m") != "2026-10", \
        "Прогноз на ноябрь расходится с пререгистрацией"
    print(f"OK: {OUT} ({OUT.stat().st_size // 1024} КБ), данные по {art['meta']['data_through']}, "
          f"январь–апрель 2027 = {art['decision']['janapr_forecast']}%, сигнал = {art['decision']['signal']}; "
          f"квантиль 0,75 = {art['decision']['janapr_q75']}%, сигнал по квантилю = {art['decision']['signal_q75']}")


if __name__ == "__main__":
    main()
