"""
Шаг 6 (этап 2). Наукаст месячного ИПЦ продуктов Алматы по недельным ценам СЗПТ (мостовое уравнение).

Данные: data/processed/szpt_weekly_almaty.csv (средние цены по Алматы, недельные, 01.11.2022 – последняя неделя).
1. Месячный индекс СЗПТ: средняя цена товара по неделям месяца → индекс корзины = геометрическое среднее
   ценовых отношений товаров к прошлому месяцу (Джевонс), РАВНЫЕ веса — весов в данных нет (ограничение).
   Товары — только общие для обеих корзин с тем же определением (ITEM_MAP: same / renamed, 10 шт.);
   9 товаров, у которых БНС с 08.01.2026 поменял определение (redefined), не используются.
   Отдельно — индекс только по овощам (картофель, лук, морковь, капуста).
2. Разрыв корзины 08.01.2026: перекрывающейся недели нет (старая корзина — по 30.12.2025, новая — с 08.01.2026).
   Сцепление по товарам: цены новой корзины умножаются на P_старая(30.12.2025) / P_новая(08.01.2026), т. е.
   ДОПУЩЕНИЕ — цена за 9 дней между 30.12 и 08.01 не изменилась. Проверка — ступенчатый дамми с 2026-01.
3. x_t — месячный рост индекса, %. Мостовые уравнения для y_t (ИПЦ продуктов Алматы, м/м, %):
   B0: y = a + b·x + c·y(−1);  B1: y = a + b·x;  B2: y = a + b·x + 11 сезонных дамми;
   эталон — ar1_seasonal h = 1 из основного бэктеста (вся история с 2011, outputs/model_backtest_monthly_detail.csv).
   Оценка — с 2022-12 (первый месяц с x); проверка вне выборки 2026-01 … 2026-10, переоценка каждый месяц только
   на прошлых месяцах. Выбор варианта — по правилу prereg §6 (Ljung–Box 12 p > 0,05, минимальная потеря 3:1,
   при разнице < 5% — проще: B1 < B0 < B2).
4. Рваный край: x месяца по первым 1, 2, 3 и всем неделям (прошлый месяц — все недели).
5. Наукаст последнего месяца с недельными данными (ноябрь 2026) — по выбранному мосту, интервал 80% из ошибок
   вне выборки (их 10 < 24 — интервал условный). Замороженный прогноз (prereg §2) только читается.

Выход: outputs/nowcast_backtest.csv, nowcast_ragged_edge.csv, nowcast_latest.csv, nowcast_index_monthly.csv,
       outputs/figures/nowcast.png
Запуск: python src/nowcast.py
AI-assisted: see AI_USE entry A29; reviewed and tested by [имена].
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.diagnostic import acorr_ljungbox

from backtest import asym_loss
from items import dm_test
from prepare_szpt import ITEM_MAP

SZPT = Path("data/processed/szpt_weekly_almaty.csv")
DATA = Path("data/processed/monthly.csv")
OUT = Path("outputs")
FIG = OUT / "figures"
FROZEN = Path("prereg/reality_check_forecast.csv")
BREAK = pd.Timestamp("2026-01-08")
OOS = pd.period_range("2026-01", "2026-10", freq="M")
VEG = ["Картофель", "Лук репчатый", "Морковь", "Капуста белокочанная"]
SIMPLER_FIRST = ["B1", "B0", "B2"]
MIN_ERRORS = 24


def common_items():
    """Товары с тем же определением в обеих корзинах: в 2026 они пришли под именем с типом same или renamed."""
    redefined = {v[0] for v in ITEM_MAP.values() if v[1] == "redefined"}
    return sorted({v[0] for v in ITEM_MAP.values()} - redefined), sorted(redefined)


def linked_prices(w, items):
    """Цены по неделям (строки — даты, столбцы — товары), новая корзина сцеплена с последней неделей старой."""
    p = w[w.item.isin(items)].pivot_table(index="date", columns="item", values="price_kzt")
    old_last = p[p.index < BREAK].iloc[-1]
    new_first = p.loc[BREAK]
    factor = old_last / new_first
    p.loc[p.index >= BREAK] = p.loc[p.index >= BREAK] * factor
    return p, factor


def monthly_growth(p, weeks=None):
    """x_t, %: Джевонс по товарам; цена месяца = средняя по неделям. weeks — сколько первых недель ТЕКУЩЕГО месяца
    брать (прошлый месяц — всегда все недели)."""
    per = p.index.to_period("M")
    full = p.groupby(per).mean()
    if weeks is None:
        cur = full
    else:
        cur = p.groupby(per).apply(lambda g: g.iloc[:weeks].mean())
    rel = np.log(cur / full.shift(1))
    return (np.exp(rel.mean(axis=1)) - 1) * 100


def design(name, y, x, idx):
    X = pd.DataFrame({"const": 1.0, "x": x.reindex(idx)}, index=idx)
    if name == "B0":
        X["y_lag1"] = pd.Series(y.values, index=y.index + 1).reindex(idx)   # y(t−1), в т. ч. для месяца после данных
    if name == "B2":
        for m in range(2, 13):
            X[f"m_{m}"] = (idx.month == m).astype(float)
    return X


def fit(name, y, x, idx):
    return sm.OLS(y.reindex(idx), design(name, y, x, idx)).fit()


def predict(res, name, y, x, t):
    X = design(name, y, x, pd.PeriodIndex([t]))
    return float(res.predict(X[res.params.index]).iloc[0])


def main():
    w = pd.read_csv(SZPT, parse_dates=["date"])
    items, redefined = common_items()
    assert set(items) <= set(w.item), "нет общих товаров в данных"
    p, factor = linked_prices(w, items)
    assert p.notna().all().all(), "пропуски цен у общих товаров"
    pv, _ = linked_prices(w, VEG)
    x = monthly_growth(p)
    xv = monthly_growth(pv)
    df = pd.read_csv(DATA, index_col="month", parse_dates=True)
    y = df["food_almaty"].copy()
    y.index = y.index.to_period("M")
    veg_cpi = df[["potato_almaty", "onion_almaty", "carrot_almaty", "cabbage_almaty"]].mean(axis=1)
    veg_cpi.index = y.index

    first = x.dropna().index.min()
    last_y = y.index.max()
    train_end = pd.Period("2025-12", "M")
    idx_all = pd.period_range(first, last_y, freq="M")
    pd.DataFrame({"x_szpt10": x, "x_veg4": xv}).reindex(pd.period_range(first, x.index.max(), freq="M")).round(4) \
        .rename_axis("month").to_csv(OUT / "nowcast_index_monthly.csv")

    # --- оценка на 2022-12 … 2025-12 (до проверки) и диагностика
    idx_tr = pd.period_range(first, train_end, freq="M")
    fits = {n: fit(n, y, x, idx_tr) for n in ["B0", "B1", "B2"]}
    lb = {n: acorr_ljungbox(r.resid, lags=[12], return_df=True).lb_pvalue.iloc[0] for n, r in fits.items()}

    # --- вне выборки, rolling
    ar1 = pd.read_csv(OUT / "model_backtest_monthly_detail.csv", parse_dates=["origin", "month"])
    ar1 = ar1[(ar1.model == "ar1_seasonal") & (ar1.h == 1)]
    ar1 = ar1.set_index(ar1["month"].dt.to_period("M")).forecast
    rows = []
    for t in OOS:
        idx = pd.period_range(first, t - 1, freq="M")
        for n in ["B0", "B1", "B2"]:
            res = fit(n, y, x, idx)
            rows.append({"month": str(t), "model": n, "forecast": predict(res, n, y, x, t), "actual": y[t],
                         "x": x[t], "n_train": len(idx)})
        rows.append({"month": str(t), "model": "ar1_seasonal", "forecast": ar1[t], "actual": y[t], "x": x[t],
                     "n_train": np.nan})
    bt = pd.DataFrame(rows)
    bt["error"] = bt.actual - bt.forecast
    bt["loss"] = asym_loss(bt.actual, bt.forecast)
    bt.round(4).to_csv(OUT / "nowcast_backtest.csv", index=False)

    summ = []
    base = bt[bt.model == "ar1_seasonal"].set_index("month")
    for n, g in bt.groupby("model", sort=False):
        g = g.set_index("month")
        r = {"model": n, "n": len(g), "MAE": g.error.abs().mean(), "RMSE": np.sqrt((g.error ** 2).mean()),
             "asym_loss": g.loss.mean(), "MAE_without_jan": g.drop("2026-01").error.abs().mean(),
             "lb12_p_insample": lb.get(n, np.nan)}
        if n != "ar1_seasonal":
            r["dm_abs_stat"], r["dm_abs_p"] = dm_test(g.error.abs() - base.error.abs(), 1)
            r["dm_asym_stat"], r["dm_asym_p"] = dm_test(g.loss - base.loss, 1)
        summ.append(r)
    summ = pd.DataFrame(summ)

    # --- выбор по правилу prereg §6 (только мосты)
    br = summ[summ.model.isin(SIMPLER_FIRST)].set_index("model")
    ok = br[br.lb12_p_insample > 0.05]
    choice = None
    if not ok.empty:
        best = ok.asym_loss.idxmin()
        choice = next(s for s in SIMPLER_FIRST if s in ok.index and ok.loc[s, "asym_loss"] <= 1.05 * ok.loc[best, "asym_loss"])
    summ["chosen"] = summ.model == choice

    # --- рваный край
    rr = []
    for t in OOS:
        idx = pd.period_range(first, t - 1, freq="M")
        n_weeks = int((p.index.to_period("M") == t).sum())
        for k in [1, 2, 3, None]:
            if k is not None and k >= n_weeks:
                continue
            xk = monthly_growth(p, weeks=k)
            for n in ["B0", "B1", "B2"]:
                res = fit(n, y, x, idx)
                xx = x.copy()
                xx[t] = xk[t]
                f = predict(res, n, y, xx, t)
                rr.append({"month": str(t), "model": n, "weeks": "все" if k is None else k, "n_weeks_in_month": n_weeks,
                           "forecast": f, "actual": y[t], "abs_error": abs(y[t] - f)})
    rr = pd.DataFrame(rr)
    rr.round(4).to_csv(OUT / "nowcast_ragged_edge.csv", index=False)

    # --- проверка сцепления: ступенчатый дамми с 2026-01 (в выборке 2022-12 … последний месяц)
    step = {}
    for n in ["B0", "B1"]:
        X = design(n, y, x, idx_all)
        X["step_2026"] = (idx_all >= pd.Period("2026-01", "M")).astype(float)
        r = sm.OLS(y.reindex(idx_all), X).fit()
        step[n] = (r.params["step_2026"], r.pvalues["step_2026"])
    jan_fit = fits["B0"]
    jan_resid = y[pd.Period("2026-01", "M")] - predict(jan_fit, "B0", y, x, pd.Period("2026-01", "M"))

    # --- наукаст последнего месяца с неделями
    t_now = x.index.max()
    weeks_now = p.index[p.index.to_period("M") == t_now]
    use = choice or "B0"
    idx = pd.period_range(first, t_now - 1, freq="M")
    latest = []
    frozen = pd.read_csv(FROZEN)
    fz = frozen[(frozen.region == "almaty") & (frozen.model == "ar1_seasonal")].iloc[0]
    for n in ["B0", "B1", "B2"]:
        res = fit(n, y, x, idx)
        point = predict(res, n, y, x, t_now)
        e = bt[bt.model == n].error
        latest.append({"month": str(t_now), "model": n, "chosen": n == use, "point": point,
                       "lo80": point + e.quantile(0.10), "hi80": point + e.quantile(0.90), "n_errors": len(e),
                       "interval_note": "условный: ошибок вне выборки меньше 24" if len(e) < MIN_ERRORS else "",
                       "x_szpt10": x[t_now], "weeks_used": ", ".join(d.strftime("%Y-%m-%d") for d in weeks_now),
                       "last_week": weeks_now.max().strftime("%Y-%m-%d"), "b": res.params["x"],
                       "c": res.params.get("y_lag1", np.nan), "a": res.params["const"]})
    latest.append({"month": str(t_now), "model": "frozen_prereg_ar1_seasonal", "chosen": False,
                   "point": fz.nov2026_point, "lo80": fz.nov2026_lo80, "hi80": fz.nov2026_hi80,
                   "n_errors": fz.n_past_errors, "interval_note": "замороженный прогноз prereg §2, не меняется"})
    latest = pd.DataFrame(latest)
    latest.round(4).to_csv(OUT / "nowcast_latest.csv", index=False)

    plot(bt, latest, x, y, idx_all)
    report(items, redefined, factor, fits, lb, summ, choice, rr, step, jan_resid, latest, x, xv, veg_cpi, y, first)
    veg_bridges(w, df)


# ---------------------------------------------------------------- объявленная доработка D19: мосты по овощам
VEG_ITEMS = {"potato": "Картофель", "onion": "Лук репчатый", "carrot": "Морковь", "cabbage": "Капуста белокочанная"}


def veg_bridges(w, df):
    """Правило объявлено до расчёта (prereg/deviations.md, D19): y_item = a + b·x_item + c·y_item(−1), оценка
    2022-12 … 2025-12, проверка 2026-01 … 2026-10 rolling; эталон — ar1_seasonal по товару из шага 2, h = 1;
    мост полезен, если Ljung–Box(12) p > 0,05 на оценке И MAE вне выборки ниже ar1. Других вариантов нет."""
    ar1_all = pd.read_csv(OUT / "items_backtest_detail.csv", parse_dates=["origin", "month"])
    ar1_all = ar1_all[(ar1_all.model == "ar1_seasonal") & (ar1_all.h == 1)]
    bt_rows, rr_rows, lat_rows, summ = [], [], [], []
    for key, name in VEG_ITEMS.items():
        p, factor = linked_prices(w, [name])
        x = monthly_growth(p)
        y = df[f"{key}_almaty"].copy()
        y.index = y.index.to_period("M")
        first = x.dropna().index.min()
        res_tr = fit("B0", y, x, pd.period_range(first, "2025-12", freq="M"))
        lb = acorr_ljungbox(res_tr.resid, lags=[12], return_df=True).lb_pvalue.iloc[0]
        a = ar1_all[ar1_all["item"] == key]
        a = a.set_index(a["month"].dt.to_period("M")).forecast
        for t in OOS:
            res = fit("B0", y, x, pd.period_range(first, t - 1, freq="M"))
            bt_rows.append({"item": key, "month": str(t), "model": "bridge", "forecast": predict(res, "B0", y, x, t),
                            "actual": y[t], "x": x[t]})
            bt_rows.append({"item": key, "month": str(t), "model": "ar1_seasonal", "forecast": a[t], "actual": y[t],
                            "x": x[t]})
            n_weeks = int((p.index.to_period("M") == t).sum())
            for k in [1, 2, 3, None]:
                if k is not None and k >= n_weeks:
                    continue
                xx = x.copy()
                xx[t] = monthly_growth(p, weeks=k)[t]
                f = predict(res, "B0", y, xx, t)
                rr_rows.append({"item": key, "month": str(t), "weeks": "все" if k is None else k,
                                "forecast": f, "actual": y[t], "abs_error": abs(y[t] - f)})
        b = pd.DataFrame([r for r in bt_rows if r["item"] == key])
        b["error"] = b.actual - b.forecast
        b["loss"] = asym_loss(b.actual, b.forecast)
        gb, ga = b[b.model == "bridge"].set_index("month"), b[b.model == "ar1_seasonal"].set_index("month")
        dm_abs = dm_test(gb.error.abs() - ga.error.abs(), 1)
        dm_asym = dm_test(gb.loss - ga.loss, 1)
        useful = bool(lb > 0.05 and gb.error.abs().mean() < ga.error.abs().mean())
        summ.append({"item": key, "item_ru": name, "b": res_tr.params["x"], "b_p": res_tr.pvalues["x"],
                     "c": res_tr.params["y_lag1"], "c_p": res_tr.pvalues["y_lag1"], "n_train": int(res_tr.nobs),
                     "lb12_p": lb, "mae_bridge": gb.error.abs().mean(), "mae_ar1": ga.error.abs().mean(),
                     "loss_bridge": gb.loss.mean(), "loss_ar1": ga.loss.mean(), "dm_abs_p": dm_abs[1],
                     "dm_asym_p": dm_asym[1], "n_oos": len(gb), "useful_by_rule": useful,
                     "link_factor": float(factor.iloc[0])})
        # наукаст последнего месяца с недельными данными
        t_now = x.index.max()
        res = fit("B0", y, x, pd.period_range(first, t_now - 1, freq="M"))
        point = predict(res, "B0", y, x, t_now)
        weeks = p.index[p.index.to_period("M") == t_now]
        lat_rows.append({"item": key, "item_ru": name, "month": str(t_now), "point": point,
                         "lo80": point + gb.error.quantile(0.10), "hi80": point + gb.error.quantile(0.90),
                         "n_errors": len(gb), "interval_note": "условный: ошибок вне выборки меньше 24",
                         "useful_by_rule": useful, "x": x[t_now],
                         "weeks_used": ", ".join(d.strftime("%Y-%m-%d") for d in weeks)})
    bt = pd.DataFrame(bt_rows)
    bt["error"] = bt.actual - bt.forecast
    bt["loss"] = asym_loss(bt.actual, bt.forecast)
    bt.round(4).to_csv(OUT / "nowcast_veg_backtest.csv", index=False)
    rr = pd.DataFrame(rr_rows)
    rr.round(4).to_csv(OUT / "nowcast_veg_ragged_edge.csv", index=False)
    summ = pd.DataFrame(summ)
    summ.round(4).to_csv(OUT / "nowcast_veg_summary.csv", index=False)
    lat = pd.DataFrame(lat_rows)
    lat.round(4).to_csv(OUT / "nowcast_veg_latest.csv", index=False)
    print("\n=== Мосты по овощам (объявленное правило D19)")
    print(summ.drop(columns=["item_ru"]).round(3).to_string(index=False))
    print("\n   Рваный край, MAE моста по числу недель:")
    print(rr.pivot_table(index="weeks", columns="item", values="abs_error", aggfunc="mean").round(3).to_string())
    print("\n   Наукаст:")
    print(lat.drop(columns=["item_ru", "weeks_used"]).round(3).to_string(index=False))
    print("   недели:", lat.weeks_used.iloc[0])


def plot(bt, latest, x, y, idx_all):
    FIG.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
    xs, ys = x.reindex(idx_all), y.reindex(idx_all)
    new = idx_all >= pd.Period("2026-01", "M")
    ax[0].scatter(xs[~new], ys[~new], s=14, label="2022-12 … 2025-12 (оценка)")
    ax[0].scatter(xs[new], ys[new], s=22, color="C3", label="2026-01 … 2026-10 (проверка)")
    ax[0].set_xlabel("x — рост индекса СЗПТ (10 общих товаров) за месяц, %")
    ax[0].set_ylabel("y — ИПЦ продуктов Алматы, м/м, %")
    ax[0].legend(fontsize=8)
    ax[0].set_title("Недельные цены СЗПТ и месячный ИПЦ", fontsize=10)
    months = [pd.Period(m) for m in bt.month.unique()]
    xi = np.arange(len(months))
    a = bt[bt.model == "ar1_seasonal"]
    ax[1].plot(xi, a.actual, "k-o", ms=4, label="факт")
    ax[1].plot(xi, a.forecast, "--", color="grey", label="ar1_seasonal (h = 1)")
    ch = latest[latest.chosen].iloc[0]
    b = bt[bt.model == ch.model]
    ax[1].plot(xi, b.forecast, "-s", ms=3, color="C0", label=f"мост {ch.model}")
    k = len(months)
    ax[1].errorbar([k], [ch.point], yerr=[[ch.point - ch.lo80], [ch.hi80 - ch.point]], fmt="s", color="C0",
                   capsize=4, label=f"наукаст {ch.month} (80%, условный)")
    fz = latest[latest.model == "frozen_prereg_ar1_seasonal"].iloc[0]
    ax[1].errorbar([k + 0.25], [fz.point], yerr=[[fz.point - fz.lo80], [fz.hi80 - fz.point]], fmt="o", color="C1",
                   capsize=4, label="замороженный прогноз 0,82%")
    ax[1].set_xticks(list(xi) + [k], [str(m)[2:] for m in months] + [ch.month[2:]], fontsize=8, rotation=45)
    ax[1].set_ylabel("%, м/м")
    ax[1].legend(fontsize=7)
    ax[1].set_title("Проверка вне выборки 2026 и наукаст", fontsize=10)
    fig.tight_layout()
    fig.savefig(FIG / "nowcast.png", dpi=150)


def report(items, redefined, factor, fits, lb, summ, choice, rr, step, jan_resid, latest, x, xv, veg_cpi, y, first):
    pd.set_option("display.width", 200)
    print(f"Общие товары ({len(items)}): {', '.join(items)}")
    print(f"Не используются — БНС поменял определение с 08.01.2026 ({len(redefined)}): {', '.join(redefined)}")
    print("Коэффициент сцепления P(30.12.2025) / P(08.01.2026): " +
          ", ".join(f"{k}: {v:.3f}" for k, v in factor.items()))
    print(f"Индекс x: {first} … {x.index.max()}; корреляция x и y (до 2025-12): "
          f"{x[:'2025-12'].corr(y.reindex(x[:'2025-12'].index)):.2f}; "
          f"индекс овощей и средний ИПЦ 4 овощей: {xv[:'2026-10'].corr(veg_cpi.reindex(xv[:'2026-10'].index)):.2f}")
    print("\n=== Оценка 2022-12 … 2025-12 (n = %d)" % int(fits["B0"].nobs))
    for n, r in fits.items():
        ps = ", ".join(f"{k} = {v:.3f} (p {r.pvalues[k]:.3f})" for k, v in r.params.items() if not k.startswith("m_"))
        print(f"   {n}: {ps}; R² = {r.rsquared:.2f}; Ljung–Box(12) p = {lb[n]:.3f}")
    print("\n=== Вне выборки 2026-01 … 2026-10 (n = 10)")
    print(summ.round(3).to_string(index=False))
    print(f"   выбор по prereg §6: {choice}")
    print("\n=== Рваный край: MAE по числу недель")
    print(rr.pivot_table(index="weeks", columns="model", values="abs_error", aggfunc="mean").round(3).to_string())
    print("\n=== Проверка сцепления: ступенчатый дамми с 2026-01 (2022-12 … 2026-10)")
    for n, (c, pv) in step.items():
        print(f"   {n}: дамми = {c:+.3f} п.п., p = {pv:.3f}")
    print(f"   остаток B0 (оценка до 2025-12) в январе 2026: {jan_resid:+.3f} п.п.")
    print("\n=== Наукаст")
    print(latest.round(3).drop(columns=["weeks_used"]).to_string(index=False))
    print("   недели:", latest.weeks_used.iloc[0])


if __name__ == "__main__":
    main()
