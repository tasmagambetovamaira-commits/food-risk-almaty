"""
Шаг 2 (этап 2). Прогнозы по 11 товарам той же заранее зафиксированной методикой, что для food_almaty.

Ничего не подбирается под товар: те же модели (ar1_seasonal, sarima из src/models.py), те же бенчмарки
(seasonal_naive, seasonal_mean3, climatology из src/benchmarks.py), тот же бэктест и интервалы — функции
monthly_backtest, decision_backtest, leakage_test из src/backtest_models.py вызываются как есть
(FIRST_ORIGIN = 2014-01, H = 6, потеря 3:1, MIN_PAST_ERRORS = 24 — из src/backtest.py).
Как и в src/reality_check.py, ряд выбирается переменной TARGET (models.TARGET / backtest_models.TARGET).
ar1_drivers не используется: для товаров драйверы не предусмотрены методикой этого шага.

Результаты (outputs/):
  items_backtest_monthly.csv   — item, model, h, n, MAE, RMSE, asym_loss, coverage80, skill_vs_naive, skill_vs_clim
  items_backtest_detail.csv    — построчный бэктест (+ item)
  items_backtest_season.csv    — сезоны 2015–2026, прогноз из октября и января, порог товара, сигналы
                                 (порог — как основной 4,88: 75-й процентиль прошлых сезонов без шоковых лет)
  items_forecast.csv           — прогноз ноябрь 2026 – апрель 2027 с 80%-интервалами
  items_season_2027.csv        — январь–апрель 2027: точка, интервал, квантиль 0,75, порог, сигналы, месяц пика
  items_peak_distribution.csv  — распределение месяца пика (декабрь–апрель) по истории
  items_quality_summary.csv    — сводка качества ar1_seasonal на h = 1

Запуск: python src/items.py            (после backtest_models.py; ~ несколько минут — SARIMA на каждом origin)
        python src/items.py --check    (дополнительно — тот же код на food_almaty для сверки с outputs/)

AI-assisted: see AI_USE entry A25; reviewed and tested by Майра, Айтуар.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from scipy import stats
import pandas as pd

import backtest
import backtest_models as bm
import models
from benchmarks import BENCHMARKS, cumulative
from explore import SHOCK_YEARS

DATA = Path("data/processed/monthly.csv")
OUT = Path("outputs")
H = bm.H
ITEMS_RU = {  # единственное место с русскими названиями товаров
    "potato": "Картофель", "cabbage": "Капуста", "onion": "Лук", "carrot": "Морковь", "flour": "Мука",
    "sugar": "Сахар", "eggs": "Яйца", "beef": "Говядина", "chicken": "Окорочка", "milk": "Молочные",
    "oil": "Масло подсолнечное", "food": "Продовольственные товары (основной ряд)",
}
MODELS_USED = ["ar1_seasonal", "sarima", "ets_seasonal", "combo_mean", "seasonal_naive", "seasonal_mean3", "climatology"]
SEASON_MODELS = ["ar1_seasonal", "sarima", "ets_seasonal", "combo_mean", "climatology", "seasonal_naive"]
SINGLES = ["ar1_seasonal", "sarima", "ets_seasonal"]          # участники комбинации combo_mean (шаг 3, D14)
PEAK_MONTHS = [12, 1, 2, 3, 4]
ANOMALY = 50.0            # рост за месяц больше 50% — показать, не исправлять
MIN_PAST_SEASONS = 3


def item_columns(df):
    # cpi_all_almaty — общий ИПЦ (шаг 4, дефлятор для IFPA), не товар
    cols = [c[:-len("_almaty")] for c in df.columns if c.endswith("_almaty") and c not in ("food_almaty", "cpi_all_almaty")]
    missing = set(cols) - set(ITEMS_RU)
    if missing:
        sys.exit(f"нет русского названия для {missing} — добавьте в ITEMS_RU")
    return cols


def validate(df, cols):
    """Месячная частота, период 2011-01…2026-10 без пропусков; аномалии > 50% за месяц — список.
    Фильтр «к предыдущему периоду» проверяет src/prepare.py при сборке monthly.csv (read_taldau)."""
    idx = df.index
    assert (idx == pd.date_range(idx.min(), idx.max(), freq="MS")).all(), "частота не месячная или есть дыры в датах"
    assert idx.min() == pd.Timestamp("2011-01-01"), "ряд должен начинаться с 2011-01"
    anomalies = []
    for c in cols:
        s = df[f"{c}_almaty"]
        if s.isna().any():
            sys.exit(f"{c}_almaty: пропуски {list(s[s.isna()].index.strftime('%Y-%m'))}")
        for m, v in s[s.abs() > ANOMALY].items():
            anomalies.append((c, m.strftime("%Y-%m"), v))
    return anomalies


def use_target(col):
    """Тот же приём, что в src/reality_check.py: модели и бэктест читают ряд из TARGET."""
    models.TARGET = col
    bm.TARGET = col


def run_item(df, col):
    """Бэктест, сезонный бэктест и прогноз для одного ряда — существующими функциями без изменений."""
    use_target(col)
    bm.ALL = {k: v for k, v in bm.ALL.items() if k in MODELS_USED}
    bm.leakage_test(df)                     # модели: ar1_seasonal, sarima, ar1_drivers, ets_seasonal, combo_mean
    backtest.leakage_test(df[col])          # бенчмарки
    detail = bm.monthly_backtest(df)
    seasons = {o: bm.decision_backtest(df, o) for o in (10, 1)}
    origin = df.index.max()
    fc = {name: bm.ALL[name](df, origin, H) for name in MODELS_USED}
    return detail, seasons, fc, origin


def monthly_summary(detail):
    g = detail.groupby(["model", "h"])
    t = pd.DataFrame({"n": g.size(), "MAE": g["error"].apply(lambda e: e.abs().mean()),
                      "RMSE": g["error"].apply(lambda e: np.sqrt((e ** 2).mean())),
                      "asym_loss": g["loss"].mean(), "coverage80": g["covered"].mean()}).reset_index()
    base = t.set_index(["model", "h"]).asym_loss
    t["skill_vs_naive"] = [1 - r.asym_loss / base[("seasonal_naive", r.h)] for r in t.itertuples()]
    t["skill_vs_clim"] = [1 - r.asym_loss / base[("climatology", r.h)] for r in t.itertuples()]
    return t


def calm_threshold(ja, before=None):
    """Порог по правилу основного порога 4,88 (src/explore.py, janapr_p75_calm): 75-й процентиль накопленного
    роста январь–апрель БЕЗ шоковых лет SHOCK_YEARS; before — только сезоны раньше этого (без утечки)."""
    s = ja.drop(SHOCK_YEARS, errors="ignore")
    if before is not None:
        s = s[s.index < before]
    return np.quantile(s.values, 0.75)


def season_table(seasons, item, ja):
    """decision_backtest считает порог по всем прошлым сезонам; для товаров пересчитываем его по правилу
    основного порога (без шоковых лет) и заново определяем bad_season и сигналы. Прогнозы и ошибки — те же."""
    rows = []
    for o, d in seasons.items():
        d = d[d.model.isin(SEASON_MODELS)].sort_values("season")
        for model, g in d.groupby("model"):
            errs = []
            for r in g.itertuples():
                q75 = np.quantile(errs, 0.75) if len(errs) >= MIN_PAST_SEASONS else np.nan
                thr = calm_threshold(ja, before=r.season)
                origin = f"{r.season - 1}-10" if o == 10 else f"{r.season}-01"
                rows.append({"season": r.season, "item": item, "model": model, "origin": origin,
                             "forecast_janapr": r.forecast, "actual_janapr": r.actual, "error": r.error,
                             "threshold_item": thr, "bad_season": r.actual > thr,
                             "signal_point": r.forecast > thr,
                             "signal_q75": (r.forecast + q75 > thr) if not np.isnan(q75) else np.nan})
                errs.append(r.error)        # ошибка этого сезона станет «прошлой» только для следующих
    return pd.DataFrame(rows)


def jan_apr(series):
    return pd.Series({y: cumulative(series[f"{y}-01":f"{y}-04"]) for y in sorted(set(series.index.year))
                      if len(series[f"{y}-01":f"{y}-04"]) == 4})


def peak_history(series):
    """Месяц максимального роста в сезоне декабрь–апрель; сезон = год января–апреля; без шоковых лет."""
    peaks = {}
    for y in sorted(set(series.index.year)):
        months = pd.DatetimeIndex([pd.Timestamp(y - 1, 12, 1)] + [pd.Timestamp(y, m, 1) for m in range(1, 5)])
        if y in SHOCK_YEARS or not all(m in series.index for m in months):
            continue
        peaks[y] = series[months].idxmax().month
    return pd.Series(peaks)


def forecast_rows(detail, fc, origin, item):
    rows = []
    for model, s in fc.items():
        for h, (m, v) in enumerate(s.items(), start=1):
            past = detail[(detail.model == model) & (detail.h == h) & (detail.month <= origin)].error
            ok = len(past) >= backtest.MIN_PAST_ERRORS
            rows.append({"item": item, "item_ru": ITEMS_RU[item], "model": model, "month": m.strftime("%Y-%m"),
                         "point": v, "lo80": v + past.quantile(0.10) if ok else np.nan,
                         "hi80": v + past.quantile(0.90) if ok else np.nan})
    return rows


def season_2027(series, seasons, fc, item):
    ja = jan_apr(series)
    threshold = calm_threshold(ja)                              # сезоны 2011–2026 без шоковых лет, как 4,88
    peaks = peak_history(series)
    mode = peaks.mode().min() if len(peaks) else np.nan
    share = (peaks == mode).mean() if len(peaks) else np.nan
    rows = []
    for model in SEASON_MODELS:
        s = fc[model]
        point = cumulative(s.loc["2027-01":"2027-04"])
        e = seasons[10].query("model == @model").error            # ошибки прогноза сезона из октября
        lo, hi, q75 = (point + np.quantile(e, q) for q in (0.10, 0.90, 0.75))
        rows.append({"item": item, "item_ru": ITEMS_RU[item], "model": model, "janapr_point": point,
                     "janapr_lo80": lo, "janapr_hi80": hi, "janapr_q75": q75, "threshold_item": threshold,
                     "signal_point": point > threshold, "signal_q75": q75 > threshold,
                     "peak_month_forecast": int(s[s.index.month.isin(PEAK_MONTHS)].idxmax().month),
                     "peak_month_hist_mode": int(mode), "peak_month_hist_share": share})
    dist = (peaks.value_counts(normalize=True).rename_axis("month").reset_index(name="share")
            .assign(item=item)[["item", "month", "share"]])
    return rows, dist, ja


NEAR_TIE = 0.03          # выигрыш над бенчмарком меньше 3% потери — «почти не отличается» (только для comment)


def comment(r):
    if r.beats_naive and r.beats_clim and r.skill_clim < NEAR_TIE:
        return f"модель лучше «как в прошлом году»; от сезонной нормы почти не отличается (выигрыш {r.skill_clim:.1%})"
    if r.beats_naive and r.beats_clim:
        return "модель лучше обоих бенчмарков"
    if r.beats_naive:
        return "модель лучше «как в прошлом году», но не лучше сезонной нормы"
    if r.beats_clim:
        return "модель лучше сезонной нормы, но не лучше «как в прошлом году»"
    return "модель не лучше бенчмарков"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="прогнать тот же код на food_almaty для сверки")
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    df = models.add_driver_growth(pd.read_csv(DATA, index_col="month", parse_dates=True))
    items = item_columns(df)
    anomalies = validate(df, items)
    print(f"Товары ({len(items)}): {', '.join(ITEMS_RU[i] for i in items)}")
    print(f"Ряды: месячные, {df.index.min():%Y-%m} … {df.index.max():%Y-%m}, без пропусков")
    print("Аномалии (рост > 50% за месяц, не исправлены): " +
          ("; ".join(f"{ITEMS_RU[c]} {m}: {v:+.1f}%" for c, m, v in anomalies) or "нет"))

    run = items + ["food"]          # food всегда: нужен для combo_comparison (шаг 3); в items_*.csv не пишется
    details, monthly, seasons_all, fc_rows, s27, dists, ja_all = [], [], [], [], [], [], {}
    for item in run:
        col = f"{item}_almaty"
        print(f"  {ITEMS_RU[item]}: бэктест…", flush=True)
        detail, seasons, fc, origin = run_item(df, col)
        detail.insert(0, "item", item)
        summ = monthly_summary(detail)
        summ.insert(0, "item", item)
        details.append(detail); monthly.append(summ)
        fc_rows += forecast_rows(detail, fc, origin, item)
        rows, dist, ja = season_2027(df[col], seasons, fc, item)
        seasons_all.append(season_table(seasons, item, ja))
        s27 += rows; dists.append(dist); ja_all[item] = ja
    use_target("food_almaty")                                  # вернуть как было

    detail = pd.concat(details, ignore_index=True); monthly = pd.concat(monthly, ignore_index=True)
    seasons = pd.concat(seasons_all, ignore_index=True)
    forecast = pd.DataFrame(fc_rows); season27 = pd.DataFrame(s27); dist = pd.concat(dists, ignore_index=True)
    keep = lambda d: d[d["item"] != "food"]
    keep(detail).to_csv(OUT / "items_backtest_detail.csv", index=False)
    keep(monthly).round(3).to_csv(OUT / "items_backtest_monthly.csv", index=False)
    keep(seasons).round(3).to_csv(OUT / "items_backtest_season.csv", index=False)
    keep(forecast).round(4).to_csv(OUT / "items_forecast.csv", index=False)
    keep(season27).round(3).to_csv(OUT / "items_season_2027.csv", index=False)
    keep(dist).round(3).to_csv(OUT / "items_peak_distribution.csv", index=False)

    q = monthly[(monthly.h == 1)]
    # «Лучшая модель» — среди тех же моделей, что до шага 3 (ar1_seasonal, sarima, бенчмарки), чтобы столбец не менялся
    # от добавления моделей; best_incl_combo — среди всех, включая ets_seasonal и combo_mean
    pick = lambda d: d.loc[d.groupby("item").asym_loss.idxmin()].set_index("item").model
    best = pick(q[~q.model.isin(["ets_seasonal", "combo_mean"])])
    best_all = pick(q)
    qs = q[q.model == "ar1_seasonal"].set_index("item")
    summary = pd.DataFrame({"item": qs.index, "item_ru": [ITEMS_RU[i] for i in qs.index],
                            "MAE": qs.MAE.values, "asym_loss": qs.asym_loss.values, "coverage80": qs.coverage80.values,
                            "skill_vs_naive": qs.skill_vs_naive.values, "skill_vs_clim": qs.skill_vs_clim.values})
    summary["beats_naive"] = np.where(summary.skill_vs_naive > 0, "да", "нет")
    summary["beats_clim"] = np.where(summary.skill_vs_clim > 0, "да", "нет")
    summary["best_model_by_asym_loss"] = summary.item.map(best)
    summary["best_incl_combo"] = summary.item.map(best_all)
    summary["comment"] = [comment(pd.Series({"beats_naive": r.beats_naive == "да", "beats_clim": r.beats_clim == "да",
                                             "skill_clim": r.skill_vs_clim}))
                          for r in summary.itertuples()]
    keep(summary).round(3).to_csv(OUT / "items_quality_summary.csv", index=False)
    print(f"OK: outputs/items_*.csv — {len(items)} товаров")

    combo_outputs(detail, monthly, season27)
    checks(df, monthly, forecast, season27, dist, ja_all, True)
    ets_report(run)


# ---------------------------------------------------------------- шаг 3: комбинация моделей
def dm_test(d, h):
    """Тест Diebold–Mariano по ряду разностей потерь d (combo − ar1); дисперсия среднего — долгосрочная
    (HAC: автоковариации до лага h−1 — у прогнозов на h шагов ошибки перекрываются), с поправкой
    Harvey–Leybourne–Newbold (1997) для малых выборок; p-значение двустороннее по t(T−1)."""
    d = np.asarray(d, float)
    T = len(d)
    dc = d - d.mean()
    gamma = [dc @ dc / T] + [dc[k:] @ dc[:-k] / T for k in range(1, h)]
    lrv = gamma[0] + 2 * sum(gamma[1:])
    if lrv <= 0:                                    # прямоугольное окно может дать отрицательную оценку
        lrv = gamma[0] + 2 * sum((1 - k / h) * g for k, g in enumerate(gamma[1:], start=1))   # окно Бартлетта
    dm = d.mean() / np.sqrt(lrv / T)
    hln = dm * np.sqrt((T + 1 - 2 * h + h * (h - 1) / T) / T)
    return hln, 2 * stats.t.sf(abs(hln), df=T - 1)


def combo_comment(r):
    if r.combo_vs_ar1_pct < 0 and r.dm_pvalue < 0.05:
        return "комбинация лучше ar1_seasonal, разница значима (DM, 5%)"
    if r.combo_vs_ar1_pct < 0:
        return "комбинация лучше ar1_seasonal, но разница незначима (DM, 5%)"
    if r.dm_pvalue < 0.05:
        return "комбинация хуже ar1_seasonal, разница значима (DM, 5%)"
    return "комбинация не лучше ar1_seasonal, разница незначима (DM, 5%)"


def combo_outputs(detail, monthly, season27):
    """outputs/combo_comparison.csv (h = 1 и 3) и outputs/combo_season_2027.csv — food и 11 товаров."""
    rows = []
    for item in [*ITEMS_RU][-1:] + [*ITEMS_RU][:-1]:              # food первым
        for h in (1, 3):
            q = monthly[(monthly["item"] == item) & (monthly.h == h)].set_index("model").asym_loss
            d = detail[(detail["item"] == item) & (detail.h == h)]
            w = d[d.model.isin(["combo_mean", "ar1_seasonal"])].pivot_table(index=["origin", "month"], columns="model",
                                                                            values="loss")
            dm, p = dm_test(w.combo_mean - w.ar1_seasonal, h)
            best = q[SINGLES].idxmin()
            rows.append({"series": item, "h": h, "loss_ar1": q.ar1_seasonal, "loss_sarima": q.sarima,
                         "loss_ets": q.ets_seasonal, "loss_combo": q.combo_mean, "best_single": best,
                         "combo_vs_ar1_pct": (q.combo_mean / q.ar1_seasonal - 1) * 100,
                         "combo_vs_best_single_pct": (q.combo_mean / q[best] - 1) * 100,
                         "dm_stat": dm, "dm_pvalue": p, "n": len(w)})
    cmp_ = pd.DataFrame(rows)
    cmp_["comment"] = [combo_comment(r) for r in cmp_.itertuples()]
    cmp_.round(4).to_csv(OUT / "combo_comparison.csv", index=False)
    s = season27[season27.model.isin(["ar1_seasonal", "combo_mean"])].rename(columns={"item": "series",
                                                                                   "threshold_item": "threshold"})
    s = s[["series", "model", "janapr_point", "janapr_lo80", "janapr_hi80", "janapr_q75", "threshold", "signal_q75"]]
    s.round(3).to_csv(OUT / "combo_season_2027.csv", index=False)
    print("OK: outputs/combo_comparison.csv, outputs/combo_season_2027.csv")


def ets_report(run):
    print("5. ETS не сошёлся (подставлена сезонная норма) — число origin по рядам:")
    for item in run:
        bad = sorted(set(models.ETS_FALLBACKS.get(f"{item}_almaty", [])))
        print(f"   {ITEMS_RU[item]}: {len(bad)}" + (f" ({', '.join(f'{o:%Y-%m}' for o in bad[:6])}{'…' if len(bad) > 6 else ''})" if bad else ""))


def checks(df, monthly, forecast, season27, dist, ja_all, with_food):
    print("\n=== Проверки")
    print("1. Тест на утечку: пройден для всех рядов (иначе скрипт упал бы с AssertionError выше)")
    if with_food:
        f = monthly[(monthly["item"] == "food") & (monthly.model == "ar1_seasonal") & (monthly.h == 1)].MAE.iloc[0]
        old = pd.read_csv(OUT / "model_backtest_monthly_summary.csv").query("model == 'ar1_seasonal' and h == 1").MAE.iloc[0]
        nov = forecast[(forecast["item"] == "food") & (forecast.model == "ar1_seasonal")].point.iloc[0]
        ja = season27[(season27["item"] == "food") & (season27.model == "ar1_seasonal")].janapr_point.iloc[0]
        print(f"2. food_almaty тем же кодом: MAE h=1 = {f:.3f} (outputs: {old:.3f}); ноябрь 2026 = {nov:.4f} "
              f"(prereg 0,82; artifact 0,8233); январь–апрель 2027 = {ja:.2f} (artifact 4,21)")
        thr = season27[(season27["item"] == "food")].threshold_item.iloc[0]
        print(f"   порог тем же кодом = {thr:.3f} (основной порог: eda_summary janapr_p75_calm = 4,875 → 4,88)")
    eda = pd.read_csv(OUT / "eda_summary.csv", index_col=0)["value"]
    print("3. Медиана январь–апрель без шоковых лет (как в explore.py) против eda_summary.csv:")
    for i in ("cabbage", "potato", "onion", "carrot"):
        med = ja_all[i].drop(SHOCK_YEARS, errors="ignore").median()
        print(f"   {ITEMS_RU[i]}: {med:.2f} (eda_summary {eda[f'janapr_median_{i}']:.2f})")
    ok = season27.peak_month_forecast.isin(PEAK_MONTHS).all() and season27.peak_month_hist_mode.isin(PEAK_MONTHS).all() \
        and dist.month.isin(PEAK_MONTHS).all()
    print(f"4. Месяц пика только из декабря–апреля: {'да' if ok else 'НЕТ'}")


if __name__ == "__main__":
    main()
