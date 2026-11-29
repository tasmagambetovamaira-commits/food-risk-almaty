"""
Шаг 5 (этап 2). Ценность модели для решения стабфонда: сколько стоили бы решения о закупке на весны 2018–2026
по трём правилам, при двух вариантах порога, и кривая экономической ценности (Richardson, 2000).

Ряды: food_almaty (основной) + 11 товаров (src/items.py). Модель — ar1_seasonal (решение D15).
Моменты решения (сезон S = январь–апрель года S, накопленный рост, prereg §5):
  nov — ОСНОВНОЙ: ноябрь S−1, данные по октябрь S−1 (как замороженный прогноз и шаги 2–4), горизонт 3–6;
  oct_early — проверка устойчивости: октябрь S−1, данные по сентябрь, горизонт 4–7;
  jan — январь S, данные по декабрь S−1, горизонт 1–4;
  feb — февраль S, данные по январь S (prereg §5, D1): известный январь + прогноз февраль–апрель, горизонт 1–3.
Правила: R0 «как в прошлом году» (факт весны S−1 > порога), R1 «точка» (прогноз > порога),
         R2 «q75» (прогноз + 75-й процентиль прошлых ошибок сезона > порога, отклонение D1);
         для справки always / never.
Пороги (закрывает D13), оба — только по веснам до S (расширяющееся окно):
  T_excl — 75-й процентиль без шоковых лет 2015, 2016, 2022 (как 4,88; items.calm_threshold);
  T_all  — 75-й процентиль по всем прошлым веснам.
Плохая весна — факт > порога того же варианта. Потеря = 3·пропуски + 1·ложные тревоги.
Ошибки для q75 — сезоны с 2015 (первый origin ≥ 2014-01, как в бэктесте), только прошлые, минимум 3 → оценка с 2018.

Главный эталон — «всегда закупать» (при s > α = 0,25 рационально закупать всегда); в таблицах — разница потерь
правила с «всегда» и «никогда». Без подгонки: квантиль 0,75 и пороги — как заданы (D1, D2a).

Выход: outputs/decision_value_{food,items,summary,seasons,best_rule}.csv, outputs/value_curve.csv,
       outputs/figures/value_curve.png
Запуск: python src/decision_value.py   (около минуты)
AI-assisted: see AI_USE entry A28; reviewed and tested by [имена].
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import backtest
import backtest_models as bm
import models
from benchmarks import cumulative
from explore import SHOCK_YEARS
from items import ITEMS_RU, MIN_PAST_SEASONS, calm_threshold, jan_apr, use_target

DATA = Path("data/processed/monthly.csv")
OUT = Path("outputs")
FIG = OUT / "figures"
SERIES = ["food"] + [k for k in ITEMS_RU if k != "food"]
FIRST_SEASON, EVAL_FROM, LAST_SEASON = 2015, 2018, 2026
UNDER, OVER = 3, 1                                    # потеря 3:1 (D03)
MOMENTS = {"nov": (10, -1), "oct_early": (9, -1), "jan": (12, -1), "feb": (1, 0)}   # (месяц последних данных, сдвиг года)
MAIN = "nov"
MOMENT_RU = {"nov": "ноябрь (данные по октябрь) — основной", "oct_early": "октябрь (данные по сентябрь) — проверка",
             "jan": "январь (данные по декабрь)", "feb": "февраль (данные по январь, prereg §5)"}
ALPHAS = np.round(np.arange(0.05, 0.951, 0.05), 2)


def thresholds(ja, season):
    past = ja[ja.index < season]
    return {"T_excl": calm_threshold(ja, before=season), "T_all": np.quantile(past.values, 0.75)}


def season_forecast(df, season, moment):
    """Прогноз накопленного роста январь–апрель сезона из момента решения; только данные до origin.
    Уже известные месяцы сезона (feb: январь) берутся фактом, остальные — прогнозом (как decision_backtest)."""
    month, shift = MOMENTS[moment]
    origin = pd.Timestamp(season + shift, month, 1)
    months = pd.date_range(f"{season}-01-01", periods=4, freq="MS")
    h = (months[-1].year - origin.year) * 12 + months[-1].month - origin.month
    fc = models.ar1_seasonal(df, origin, h)
    known = df[models.TARGET][months[months <= origin]]
    return cumulative(pd.concat([known, fc[months[months > origin]]])), origin


def season_rows(df, s):
    col = f"{s}_almaty"
    use_target(col)
    ja = jan_apr(df[col])
    rows = []
    for moment in MOMENTS:
        errs = []                                     # прошлые ошибки сезона (факт − прогноз) этого момента
        for season in range(FIRST_SEASON, LAST_SEASON + 1):
            point, origin = season_forecast(df, season, moment)
            actual = ja[season]
            q75 = np.quantile(errs, 0.75) if len(errs) >= MIN_PAST_SEASONS else np.nan
            for var, thr in thresholds(ja, season).items():
                rows.append({"series": s, "moment": moment, "season": season, "origin": origin.strftime("%Y-%m"),
                             "threshold_variant": var, "threshold": thr, "actual": actual,
                             "last_spring": ja[season - 1], "point": point, "q75_err": q75,
                             "past_errors": len(errs), "point_q75": point + q75,
                             "errors_for_alpha": list(errs)})
            errs.append(actual - point)              # станет «прошлой» только для следующих сезонов
    use_target("food_almaty")
    d = pd.DataFrame(rows)
    d["bad"] = d.actual > d.threshold
    d["R0"] = d.last_spring > d.threshold
    d["R1"] = d.point > d.threshold
    d["R2"] = np.where(d.q75_err.notna(), d.point_q75 > d.threshold, np.nan)
    d["always"], d["never"] = True, False
    return d


RULES = ["R0", "R1", "R2", "always", "never"]


def score(bad, sig):
    bad, sig = np.asarray(bad, bool), np.asarray(sig, bool)
    h, f = int((sig & bad).sum()), int((sig & ~bad).sum())
    m, c = int((~sig & bad).sum()), int((~sig & ~bad).sum())
    return {"n": len(bad), "bad": int(bad.sum()), "hits": h, "misses": m, "false_alarms": f, "correct_no": c,
            "loss": UNDER * m + OVER * f, "hit_rate": h / (h + m) if h + m else np.nan,
            "false_alarm_ratio": f / (h + f) if h + f else np.nan,
            "false_alarm_rate": f / (f + c) if f + c else np.nan}


def table(d, by):
    e = d[d.season >= EVAL_FROM]
    rows = []
    for key, g in e.groupby(by):
        for rule in RULES:
            rows.append({**dict(zip(by, key)), "rule": rule, **score(g.bad, g[rule].astype(bool))})
    return add_refs(pd.DataFrame(rows), by)


def add_refs(t, by):
    """s — частота дорогих весен; разница потерь правила с «всегда» и «никогда» (минус — правило лучше)."""
    t["s"] = t.bad / t.n
    ref = t.set_index([*by, "rule"]).loss
    t["loss_minus_always"] = [r.loss - ref[(*[getattr(r, b) for b in by], "always")] for r in t.itertuples()]
    t["loss_minus_never"] = [r.loss - ref[(*[getattr(r, b) for b in by], "never")] for r in t.itertuples()]
    return t


def best_rule(t, moment=MAIN):
    """Лучшее правило по товару (минимальная потеря 3:1), ничьи — все через запятую."""
    rows = []
    for (s, var), g in t[t.moment == moment].groupby(["series", "threshold_variant"]):
        m = g.loss.min()
        rows.append({"series": s, "series_ru": ITEMS_RU[s], "moment": moment, "threshold_variant": var,
                     "best_rules": ", ".join(g[g.loss == m].rule), "best_loss": m,
                     **{f"loss_{r}": g.set_index("rule").loss[r] for r in RULES},
                     "s": g.s.iloc[0], "bad": g.bad.iloc[0], "n": g.n.iloc[0]})
    out = pd.DataFrame(rows)
    out["order"] = out.series.map({k: i for i, k in enumerate(SERIES)})
    return out.sort_values(["threshold_variant", "order"]).drop(columns="order")


def value_curve(d):
    """V(α) по Richardson (2000): E в долях L = α·(H+F)/N + M/N; E_clim = min(α, s); E_perfect = α·s.
    R2_opt — квантиль ошибок 1 − α вместо 0,75 (те же прошлые ошибки)."""
    e = d[d.season >= EVAL_FROM].copy()
    rows = []
    for (scope_s, moment, var), g in [((s, m, v), g) for (s, m, v), g in e.groupby(["series", "moment", "threshold_variant"])] + \
            [(("ALL", m, v), g) for (m, v), g in e.groupby(["moment", "threshold_variant"])]:
        n, s_ = len(g), g.bad.mean()
        for a in ALPHAS:
            e_clim, e_perf = min(a, s_), a * s_
            sigs = {r: g[r].astype(bool) for r in ["R0", "R1", "R2", "always", "never"]}
            sigs["R2_opt"] = pd.Series([r.point + np.quantile(r.errors_for_alpha, 1 - a) > r.threshold
                                        for r in g.itertuples()], index=g.index)
            for rule, sig in sigs.items():
                sc = score(g.bad, sig)
                e_rule = a * (sc["hits"] + sc["false_alarms"]) / n + sc["misses"] / n
                v = (e_clim - e_rule) / (e_clim - e_perf) if e_clim > e_perf else np.nan
                rows.append({"series": scope_s, "moment": moment, "threshold_variant": var, "alpha": a, "rule": rule,
                             "s": s_, "E_rule": e_rule, "E_clim": e_clim, "E_perfect": e_perf, "V": v})
    return pd.DataFrame(rows)


def plot(vc):
    FIG.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True, sharey=True)
    names = {"R0": "R0 как в прошлом году", "R1": "R1 точка", "R2": "R2 q75", "R2_opt": "R2 квантиль 1−α"}
    for i, scope in enumerate(["food", "ALL"]):
        for j, moment in enumerate(["nov", "feb"]):
            ax = axes[i, j]
            g = vc[(vc.series == scope) & (vc.moment == moment) & (vc.threshold_variant == "T_excl")]
            for rule, lbl in names.items():
                x = g[g.rule == rule]
                ax.plot(x.alpha, x.V, marker="o", ms=3, label=lbl)
            ax.axhline(0, color="grey", lw=0.8)
            ax.axvline(0.25, color="red", ls="--", lw=1)
            ax.text(0.26, 0.9, "α = 0,25 (наше 3:1)", color="red", fontsize=8)
            ax.set_ylim(-1.5, 1.05)
            ax.set_title(f"{'Продукты, Алматы' if scope == 'food' else 'Все 12 рядов'} — {MOMENT_RU[moment]}", fontsize=10)
            ax.set_xlabel("α = C / L (стоимость закупки / потеря от пропуска)")
            ax.set_ylabel("ценность V")
    axes[0, 0].legend(fontsize=8, loc="lower left")
    fig.suptitle("Кривая экономической ценности (Richardson, 2000), порог T_excl, весны 2018–2026. "
                 "V = 1 — идеальный прогноз, V = 0 — лучшее из «всегда» / «никогда»", fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "value_curve.png", dpi=150)


def leakage(df):
    """Существующий тест на утечку (bm.leakage_test — все модели, backtest.leakage_test — бенчмарки) по каждому ряду
    + наш: порча данных после origin не меняет прогноз сезона ни из одного момента."""
    for s in SERIES:
        col = f"{s}_almaty"
        use_target(col)
        bm.leakage_test(df)
        backtest.leakage_test(df[col])
        for moment in MOMENTS:
            for season in (2018, 2022):
                p, origin = season_forecast(df, season, moment)
                spoiled = df.copy()
                spoiled.loc[spoiled.index > origin, col] = 999.0
                p2, _ = season_forecast(spoiled, season, moment)
                assert np.isclose(p, p2), f"УТЕЧКА: {s} {moment} {season}"
    use_target("food_almaty")
    print("Тест на утечку пройден: 12 рядов × все модели и бенчмарки + прогноз сезона из nov / oct_early / jan / feb.")


def main():
    df = models.add_driver_growth(pd.read_csv(DATA, index_col="month", parse_dates=True))
    leakage(df)
    d = pd.concat([season_rows(df, s) for s in SERIES], ignore_index=True)
    d["moment_order"] = d.moment.map({m: i for i, m in enumerate(MOMENTS)})
    d = d.sort_values(["moment_order", "series", "season", "threshold_variant"], kind="stable").drop(columns="moment_order")
    d.drop(columns="errors_for_alpha").round(3).to_csv(OUT / "decision_value_seasons.csv", index=False)
    by = ["series", "moment", "threshold_variant"]
    t = table(d, by)
    t["mo"] = t.moment.map({m: i for i, m in enumerate(MOMENTS)})
    t = t.sort_values(["mo", "series", "threshold_variant"], kind="stable").drop(columns="mo")
    t[t.series == "food"].round(3).to_csv(OUT / "decision_value_food.csv", index=False)
    t[t.series != "food"].round(3).to_csv(OUT / "decision_value_items.csv", index=False)
    summ = t.groupby(["moment", "threshold_variant", "rule"], sort=False)[["n", "bad", "hits", "misses", "false_alarms",
                                                                           "correct_no", "loss"]].sum().reset_index()
    summ["hit_rate"] = summ.hits / (summ.hits + summ.misses)
    summ["false_alarm_ratio"] = summ.false_alarms / (summ.hits + summ.false_alarms)
    summ["false_alarm_rate"] = summ.false_alarms / (summ.false_alarms + summ.correct_no)
    summ = add_refs(summ, ["moment", "threshold_variant"])
    summ.round(3).to_csv(OUT / "decision_value_summary.csv", index=False)
    br = best_rule(t)
    br.round(3).to_csv(OUT / "decision_value_best_rule.csv", index=False)
    vc = value_curve(d)
    vc.round(4).to_csv(OUT / "value_curve.csv", index=False)
    plot(vc)
    print("OK: outputs/decision_value_{food,items,summary,seasons,best_rule}.csv, value_curve.csv, figures/value_curve.png")
    report(d, t, summ, vc, br)


def report(d, t, summ, vc, br):
    pd.set_option("display.width", 220)
    order = list(MOMENTS)
    print("\n=== food: потеря 3:1 (пропуски / ложные тревоги), весны 2018–2026")
    f = t[t.series == "food"]
    f = f.assign(cell=f.loss.astype(str) + " (" + f.misses.astype(str) + "/" + f.false_alarms.astype(str) + ")")
    pv = f.pivot_table(index=["moment", "rule"], columns="threshold_variant", values="cell", aggfunc="first")
    print(pv.reindex([(m, r) for m in order for r in RULES]).to_string())
    print("   s (food):", {(m, v): round(g.s.iloc[0], 2) for (m, v), g in f.groupby(["moment", "threshold_variant"])})
    print("\n=== Все 12 рядов: потеря 3:1 (разница со «всегда»)")
    summ = summ.assign(cell=summ.loss.astype(int).astype(str) + " (" + summ.loss_minus_always.map("{:+.0f}".format) + ")")
    pv = summ.pivot_table(index=["moment", "rule"], columns="threshold_variant", values="cell", aggfunc="first")
    print(pv.reindex([(m, r) for m in order for r in RULES]).to_string())
    print("\n=== Сверка с D1 (food, порог по всем прошлым сезонам = T_all, R1 / R2: поймано / ложные / пропущено, потеря)")
    for m, ref in [("nov", "из октября: точка 0/0/3 (9), квантиль 3/6/0 (6)"), ("feb", "из января: точка 0/0/3 (9), квантиль 2/3/1 (6)")]:
        x = f[(f.moment == m) & (f.threshold_variant == "T_all")].set_index("rule")
        print(f"   {m}: R1 {x.loc['R1', 'hits']}/{x.loc['R1', 'false_alarms']}/{x.loc['R1', 'misses']} ({x.loc['R1', 'loss']}), "
              f"R2 {x.loc['R2', 'hits']}/{x.loc['R2', 'false_alarms']}/{x.loc['R2', 'misses']} ({x.loc['R2', 'loss']}); D1 {ref}")
    s69 = summ.query("moment == 'nov' and threshold_variant == 'T_excl' and rule == 'R2'").loss.iloc[0]
    print(f"\nСверка с шагом 4: q75, nov, T_excl, 12 рядов = {s69} (ifpa_signal_summary.csv: 69)")
    print("\n=== food, сезоны (T_excl / T_all): точка, q75, факт, пороги")
    g = d[(d.series == "food") & (d.season >= EVAL_FROM)]
    w = g.pivot_table(index=["moment", "season"], columns="threshold_variant", values=["threshold", "R2"], aggfunc="first")
    w.columns = [f"{a}_{b}" for a, b in w.columns]
    base = g[g.threshold_variant == "T_excl"].set_index(["moment", "season"])[["point", "point_q75", "actual"]]
    print(base.join(w).reindex([(m, y) for m in order for y in range(EVAL_FROM, LAST_SEASON + 1)]).round(2).to_string())
    print("\n=== Лучшее правило по ряду (nov), ничьи через запятую")
    print(br[["series_ru", "threshold_variant", "best_rules", "best_loss", "loss_R0", "loss_R1", "loss_R2",
              "loss_always", "loss_never", "bad"]].to_string(index=False))
    print("\n=== Диапазон α, где V > 0 (лучше и «всегда», и «никогда»), T_excl")
    for scope in ["food", "ALL"]:
        for moment in order:
            for rule in ["R0", "R1", "R2", "R2_opt"]:
                x = vc[(vc.series == scope) & (vc.moment == moment) & (vc.threshold_variant == "T_excl") & (vc.rule == rule)]
                pos = x[x.V > 0].alpha.tolist()
                v25 = x[x.alpha == 0.25].V.iloc[0]
                print(f"   {scope:<5} {moment:<9} {rule:<7} V(0,25) = {v25:+.2f}; V > 0 при α: {pos if pos else 'нигде'}")


if __name__ == "__main__":
    main()
