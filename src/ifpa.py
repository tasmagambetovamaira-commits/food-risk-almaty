"""
Шаг 4 (этап 2). Светофор аномалий цен — индикатор FAO IFPA (ЦУР 2.c.1) для food_almaty и 11 товаров.

Методика — метаданные ЦУР 2.c.1 (docs/sources/sdg_2c1_metadata.pdf, конспект и наши выборы —
docs/sources/ifpa_method_notes.md):
  CQGR_t = (P_t / P_{t-3})^(1/3) − 1,  CAGR_t = (P_t / P_{t-12})^(1/12) − 1          (стр. 2, формула 1)
  IQ = (CQGR_yt − среднее CQGR месяца t) / σ,  IA — то же для CAGR                  (стр. 4, формула 2)
  IFPA = 0,4·IQ + 0,6·IA                                                             (стр. 5, формула 3)
  цвет: IFPA ≥ 1 — аномально высокие (red), 0,5 ≤ IFPA < 1 — умеренно высокие (yellow), иначе — green
  (стр. 3–4). Отдельной категории для низких цен в методике нет — только флаг below_normal (IFPA < −0,5).
Норма для месяца m года y — только годы ДО y (расширяющееся окно, без подглядывания), минимум 5 лет,
шоковые годы не исключаются (решение D16); вариант *_excl_shock — норма без 2015, 2016, 2022 (для сравнения).
Уровень цены: цепной индекс из месячного роста monthly.csv, I_2011-01 = 100 (номинальный — см. notes).

Выход: outputs/ifpa_monthly.csv, outputs/ifpa_latest.csv, outputs/ifpa_signal_backtest.csv,
       outputs/ifpa_signal_summary.csv
Запуск: python src/ifpa.py   (несколько секунд; нужен outputs/items_backtest_season.csv и
        outputs/model_backtest_decision_oct.csv — для сравнения с правилом квантиля)
AI-assisted: see AI_USE entry A27; reviewed and tested by [имена].
"""

from pathlib import Path

import numpy as np
import pandas as pd

from explore import SHOCK_YEARS
from items import ITEMS_RU, calm_threshold, jan_apr, season_table

DATA = Path("data/processed/monthly.csv")
OUT = Path("outputs")
GAMMA = 0.4              # вес квартальной части, стр. 5
MIN_YEARS = 5            # минимум прошлых лет для нормы месяца (D16)
START = "2013-01"        # с какого месяца пишем ifpa_monthly.csv
SERIES = ["food"] + [k for k in ITEMS_RU if k != "food"]
MONTHS_RU = {1: "января", 2: "февраля", 3: "марта", 4: "апреля", 5: "мая", 6: "июня", 7: "июля", 8: "августа",
             9: "сентября", 10: "октября", 11: "ноября", 12: "декабря"}


def level_index(growth_pct):
    """I_t = I_{t-1}·(1 + g_t/100), I_первый месяц = 100 (рост первого месяца не используется)."""
    factors = 1 + growth_pct / 100
    factors.iloc[0] = 1.0
    return 100 * factors.cumprod()


def cgr(index, months):
    """Сложный темп роста за `months` месяцев, в среднем за месяц (формула 1, стр. 2)."""
    return (index / index.shift(months)) ** (1 / months) - 1


def norm(x, exclude=()):
    """Для каждого месяца: среднее и σ того же календарного месяца по годам ДО этого года
    (минимум MIN_YEARS значений, иначе NaN). Веса равные — в документе веса не заданы (см. notes)."""
    mean, sd, n = pd.Series(np.nan, x.index), pd.Series(np.nan, x.index), pd.Series(0, x.index)
    for t in x.index:
        base = x[(x.index.month == t.month) & (x.index.year < t.year) & ~x.index.year.isin(exclude)].dropna()
        n[t] = len(base)
        if len(base) >= MIN_YEARS:
            mean[t], sd[t] = base.mean(), base.std(ddof=1)
    return mean, sd, n


def color(v):
    if pd.isna(v):
        return np.nan
    return "red" if v >= 1 else "yellow" if v >= 0.5 else "green"


def ifpa_series(growth, exclude=()):
    idx = level_index(growth)
    q, a = cgr(idx, 3), cgr(idx, 12)
    mq, sq, nq = norm(q, exclude)
    ma, sa, na = norm(a, exclude)
    iq, ia = (q - mq) / sq, (a - ma) / sa
    f = GAMMA * iq + (1 - GAMMA) * ia
    return pd.DataFrame({"index": idx, "cqgr": q, "cagr": a, "norm_cqgr": mq, "sd_cqgr": sq, "n_years_q": nq,
                         "norm_cagr": ma, "sd_cagr": sa, "n_years_a": na, "iq": iq, "ia": ia, "ifpa": f})


def real_growth(df, s):
    """Рост реальной цены, %: индекс товара / индекс общего ИПЦ г. Алматы (cpi_all_almaty) — как рекомендует FAO
    (стр. 4, разд. 4.b). (1 + g/100) / (1 + c/100) − 1 — то же, что рост отношения двух цепных индексов."""
    return ((1 + df[f"{s}_almaty"] / 100) / (1 + df["cpi_all_almaty"] / 100) - 1) * 100


def compute(df, real=False):
    out = []
    for s in SERIES:
        g = real_growth(df, s) if real else df[f"{s}_almaty"]
        base = ifpa_series(g)
        calm = ifpa_series(g, exclude=SHOCK_YEARS)
        base["color"] = base.ifpa.map(color)
        base["below_normal"] = np.where(base.ifpa.notna(), base.ifpa < -0.5, np.nan)
        base["ifpa_excl_shock"] = calm.ifpa
        base["color_excl_shock"] = calm.ifpa.map(color)
        out.append(base.assign(series=s).rename_axis("month").reset_index())
    return pd.concat(out, ignore_index=True)


def latest_table(m):
    last = m.month.max()
    rows = []
    for r in m[m.month == last].itertuples():
        q3, nq3 = (1 + r.cqgr) ** 3 - 1, (1 + r.norm_cqgr) ** 3 - 1          # в пересчёте на 3 месяца
        a12, na12 = (1 + r.cagr) ** 12 - 1, (1 + r.norm_cagr) ** 12 - 1      # на 12 месяцев
        word = "выше" if r.ifpa >= 0 else "ниже"
        rows.append({"series": r.series, "series_ru": ITEMS_RU[r.series], "month": last.strftime("%Y-%m"),
                     "cqgr_pct": r.cqgr * 100, "cagr_pct": r.cagr * 100,
                     "norm_cqgr_pct": r.norm_cqgr * 100, "norm_cagr_pct": r.norm_cagr * 100,
                     "ifpa": r.ifpa, "color": r.color, "ifpa_excl_shock": r.ifpa_excl_shock,
                     "color_excl_shock": r.color_excl_shock,
                     "comment": f"за 3 месяца {q3:+.1%}, обычно для {MONTHS_RU[last.month]} {nq3:+.1%}; за 12 месяцев "
                                f"{a12:+.1%}, обычно {na12:+.1%}; итог — на {abs(r.ifpa):.2f} σ {word} нормы"})
    return pd.DataFrame(rows)


def q75_signals(df):
    """Правило квантиля 0,75 из октября (отклонение D1), модель ar1_seasonal, порог без шоковых лет —
    товары из items_backtest_season.csv; food — тем же кодом (items.season_table) из model_backtest_decision_oct.csv."""
    it = pd.read_csv(OUT / "items_backtest_season.csv")
    it = it[(it.model == "ar1_seasonal") & it.origin.str.endswith("-10")]
    d = pd.read_csv(OUT / "model_backtest_decision_oct.csv")
    food = season_table({10: d[d.model == "ar1_seasonal"]}, "food", jan_apr(df["food_almaty"]))
    q = pd.concat([it, food], ignore_index=True)
    return q.set_index(["item", "season"]).signal_q75


def signal_backtest(df, m):
    q75 = q75_signals(df)
    rows = []
    for s in SERIES:
        ja = jan_apr(df[f"{s}_almaty"])
        g = m[m.series == s].set_index("month")
        for season in range(2015, 2027):
            if season not in ja.index:
                continue
            thr = calm_threshold(ja, before=season)
            months = [pd.Timestamp(season - 1, k, 1) for k in (10, 11, 12)]
            c = [g.color.get(t, np.nan) for t in months]
            ce = [g.color_excl_shock.get(t, np.nan) for t in months]
            known = lambda cs: [x for x in cs if isinstance(x, str)]
            sq = q75.get((s, season), np.nan)
            rows.append({"series": s, "season": season, "color_oct": c[0], "color_nov": c[1], "color_dec": c[2],
                         "ifpa_oct": g.ifpa.get(months[0], np.nan), "threshold": thr, "actual_janapr": ja[season],
                         "bad_season": ja[season] > thr,
                         "signal_red": ("red" in c) if len(known(c)) == 3 else np.nan,
                         "signal_red_oct": (c[0] == "red") if isinstance(c[0], str) else np.nan,
                         "signal_red_excl_shock": ("red" in ce) if len(known(ce)) == 3 else np.nan,
                         "signal_q75_oct": sq if isinstance(sq, (bool, np.bool_)) else np.nan})
    return pd.DataFrame(rows)


def score(bad, sig):
    bad, sig = bad.astype(bool), sig.astype(bool)
    hits, fa = int((sig & bad).sum()), int((sig & ~bad).sum())
    miss, cn = int((~sig & bad).sum()), int((~sig & ~bad).sum())
    return {"hits": hits, "false_alarms": fa, "misses": miss, "correct_no": cn, "loss_3to1": 3 * miss + fa}


RULES = {"ifpa": "signal_red", "ifpa_oct": "signal_red_oct", "q75": "signal_q75_oct"}


def summary(bt):
    """Все правила — на одних и тех же сезонах: где определены и светофор (окт–дек), и правило квантиля.
    Вариант без шоковых лет в норме — на своих сезонах (норма набирает 5 лет позже) вместе с q75 на тех же."""
    rows = []
    for s in SERIES + ["ALL"]:
        b = bt if s == "ALL" else bt[bt.series == s]
        c = b.dropna(subset=["signal_red", "signal_q75_oct"])
        r = {"series": s, "series_ru": "Все 12 рядов" if s == "ALL" else ITEMS_RU[s],
             "seasons": f"{c.season.min()}–{c.season.max()}", "n_seasons": len(c), "bad_seasons": int(c.bad_season.sum())}
        for name, col in RULES.items():
            r.update({f"{name}_{k}": v for k, v in score(c.bad_season, c[col]).items()})
        r.update({f"never_{k}": v for k, v in score(c.bad_season, pd.Series(False, c.index)).items()})
        e = b.dropna(subset=["signal_red_excl_shock", "signal_q75_oct"])
        r.update({"excl_n_seasons": len(e), "excl_bad_seasons": int(e.bad_season.sum())})
        r.update({f"excl_ifpa_{k}": v for k, v in score(e.bad_season, e.signal_red_excl_shock).items()})
        r.update({f"excl_q75_{k}": v for k, v in score(e.bad_season, e.signal_q75_oct).items()})
        rows.append(r)
    return pd.DataFrame(rows)


def main():
    df = pd.read_csv(DATA, index_col="month", parse_dates=True)
    m = compute(df)
    cols = ["series", "month", "cqgr", "cagr", "iq", "ia", "ifpa", "color", "below_normal", "ifpa_excl_shock",
            "color_excl_shock", "norm_cqgr", "sd_cqgr", "n_years_q", "norm_cagr", "sd_cagr", "n_years_a", "index"]
    out = m[m.month >= START][cols].copy()
    out["month"] = out.month.dt.strftime("%Y-%m")
    out.round(6).to_csv(OUT / "ifpa_monthly.csv", index=False)
    lat = latest_table(m)
    lat.round(3).to_csv(OUT / "ifpa_latest.csv", index=False)
    bt = signal_backtest(df, m)
    bt.round(3).to_csv(OUT / "ifpa_signal_backtest.csv", index=False)
    sm = summary(bt)
    sm.to_csv(OUT / "ifpa_signal_summary.csv", index=False)
    print("OK: outputs/ifpa_monthly.csv, ifpa_latest.csv, ifpa_signal_backtest.csv, ifpa_signal_summary.csv")
    checks(df, m)
    real_sensitivity(df, m, cols, sm)


def real_sensitivity(df, m, cols, sm):
    """Чувствительность: IFPA по реальным ценам. Основной вариант (сайт, артефакт) — номинальный (D16)."""
    r = compute(df, real=True)
    out = r[r.month >= START][cols].copy()
    out["month"] = out.month.dt.strftime("%Y-%m")
    out.round(6).to_csv(OUT / "ifpa_real_monthly.csv", index=False)
    lat_r = latest_table(r)
    lat_r.round(3).to_csv(OUT / "ifpa_real_latest.csv", index=False)
    smr = summary(signal_backtest(df, r))
    print("\n=== Чувствительность: реальные цены (товар / общий ИПЦ г. Алматы)")
    print("OK: outputs/ifpa_real_monthly.csv, outputs/ifpa_real_latest.csv")
    lat_n = latest_table(m).set_index("series")
    lat_r = lat_r.set_index("series")
    sn, sr = sm.set_index("series"), smr.set_index("series")
    print(f"{'ряд':<40} {'красных: ном.':>13} {'реал.':>6} | {'2026-10 ном.':>14} {'реал.':>14} | "
          f"{'красный в октябре, потеря 3:1: ном.':>36} {'реал.':>5} {'(поймано ном./реал. из)':>24}")
    for s in SERIES + ["ALL"]:
        if s == "ALL":
            red_n = (m.dropna(subset=["ifpa"]).color == "red").mean()
            red_r = (r.dropna(subset=["ifpa"]).color == "red").mean()
            ln = lr = ""
        else:
            red_n = (m[(m.series == s)].dropna(subset=["ifpa"]).color == "red").mean()
            red_r = (r[(r.series == s)].dropna(subset=["ifpa"]).color == "red").mean()
            ln = f"{lat_n.loc[s, 'ifpa']:+.2f} {lat_n.loc[s, 'color']}"
            lr = f"{lat_r.loc[s, 'ifpa']:+.2f} {lat_r.loc[s, 'color']}"
        name = "Все 12 рядов" if s == "ALL" else ITEMS_RU[s]
        hits = f"{sn.loc[s, 'ifpa_oct_hits']}/{sr.loc[s, 'ifpa_oct_hits']} из {sn.loc[s, 'bad_seasons']}"
        print(f"{name:<40} {red_n:>13.1%} {red_r:>6.1%} | {ln:>14} {lr:>14} | {sn.loc[s, 'ifpa_oct_loss_3to1']:>36} "
              f"{sr.loc[s, 'ifpa_oct_loss_3to1']:>5} {hits:>24}")
    print(f"   для сравнения (те же сезоны): квантиль 0,75 из октября — потеря {sn.loc['ALL', 'q75_loss_3to1']}, "
          f"«никогда» — {sn.loc['ALL', 'never_loss_3to1']}; ложные тревоги «красный в октябре»: "
          f"ном. {sn.loc['ALL', 'ifpa_oct_false_alarms']}, реал. {sr.loc['ALL', 'ifpa_oct_false_alarms']}")


def checks(df, m):
    print("\n=== Проверки")
    # 1. Обратный пересчёт индекса в рост
    worst = 0.0
    for s in SERIES:
        g = df[f"{s}_almaty"]
        back = (level_index(g).pct_change() * 100).iloc[1:]
        worst = max(worst, (back - g.iloc[1:]).abs().max())
    print(f"1. Индекс → месячный рост: максимальное расхождение с monthly.csv = {worst:.2e} п.п.")
    # 1b. Методические разрывы: рост в январе 2021 и 2026 против прочих январей (z-оценка)
    print("   Январи на стыках классификации (2021-01, 2026-01): z относительно остальных январей")
    for s in SERIES:
        g = df[f"{s}_almaty"]
        jan = g[g.index.month == 1]
        z = {y: (jan[f"{y}-01"].iloc[0] - jan.drop(pd.Timestamp(f"{y}-01-01")).mean()) / jan.drop(pd.Timestamp(f"{y}-01-01")).std()
             for y in (2021, 2026)}
        flag = " ← |z| > 2" if max(abs(v) for v in z.values()) > 2 else ""
        print(f"   {ITEMS_RU[s]:<40} 2021: {z[2021]:+.2f}  2026: {z[2026]:+.2f}{flag}")
    # 2. Ручной пример: капуста, 2022-03
    manual(df)
    # 3. Без подглядывания: обрезка на 2020-12
    cut = compute(df[:"2020-12"])
    a = m[m.month <= "2020-12"].set_index(["series", "month"])
    b = cut.set_index(["series", "month"])
    same = all(np.allclose(a[c].astype(float), b[c].astype(float), equal_nan=True)
               for c in ("cqgr", "cagr", "iq", "ia", "ifpa", "ifpa_excl_shock"))
    same_c = a.color.fillna("-").equals(b.color.fillna("-"))
    print(f"3. Обрезка данных на 2020-12: IFPA и цвета за 2011–2020 не изменились — {'да' if same and same_c else 'НЕТ'}")
    # 4. Доля цветов
    print("4. Доля месяцев по цветам (все месяцы с IFPA):")
    for s in SERIES:
        g = m[(m.series == s) & m.ifpa.notna()]
        sh = g.color.value_counts(normalize=True)
        print(f"   {ITEMS_RU[s]:<40} n={len(g):>3}  red {sh.get('red', 0):5.1%}  yellow {sh.get('yellow', 0):5.1%}  "
              f"green {sh.get('green', 0):5.1%}  (ниже −0,5: {(g.ifpa < -0.5).mean():5.1%}; "
              f"σ(IFPA) = {g.ifpa.std():.2f}; corr(IQ, IA) = {g.iq.corr(g.ia):.2f})")
    first = m[m.ifpa.notna()].groupby("series").month.min().dt.strftime("%Y-%m")
    print(f"   Первый месяц с IFPA: {first.iloc[0]} (у всех рядов одинаково: {first.nunique() == 1})")


def manual(df):
    """Расчёт IFPA вручную, по шагам, для капусты в марте 2022 — независимо от compute()."""
    g = df["cabbage_almaty"]
    idx = level_index(g)
    t = pd.Timestamp("2022-03-01")
    print("2. Ручной расчёт: капуста, март 2022")
    q = (idx[t] / idx[t - pd.DateOffset(months=3)]) ** (1 / 3) - 1
    print(f"   индекс: дек-2021 = {idx['2021-12-01']:.2f}, мар-2022 = {idx[t]:.2f}, мар-2021 = {idx['2021-03-01']:.2f}")
    print(f"   CQGR = ({idx[t]:.2f} / {idx['2021-12-01']:.2f})^(1/3) − 1 = {q:.4f}")
    qs = {y: (idx[f"{y}-03-01"] / idx[f"{y - 1}-12-01"]) ** (1 / 3) - 1 for y in range(2012, 2022)}
    print("   CQGR марта по прошлым годам: " + ", ".join(f"{y}: {v:.4f}" for y, v in qs.items()))
    mq, sq = np.mean(list(qs.values())), np.std(list(qs.values()), ddof=1)
    iq = (q - mq) / sq
    print(f"   норма = {mq:.4f}, σ = {sq:.4f} (n = {len(qs)}), IQ = ({q:.4f} − {mq:.4f}) / {sq:.4f} = {iq:.3f}")
    a = (idx[t] / idx["2021-03-01"]) ** (1 / 12) - 1
    print(f"   CAGR = ({idx[t]:.2f} / {idx['2021-03-01']:.2f})^(1/12) − 1 = {a:.4f}")
    as_ = {y: (idx[f"{y}-03-01"] / idx[f"{y - 1}-03-01"]) ** (1 / 12) - 1 for y in range(2012, 2022)}
    print("   CAGR марта по прошлым годам: " + ", ".join(f"{y}: {v:.4f}" for y, v in as_.items()))
    ma, sa = np.mean(list(as_.values())), np.std(list(as_.values()), ddof=1)
    ia = (a - ma) / sa
    print(f"   норма = {ma:.4f}, σ = {sa:.4f} (n = {len(as_)}), IA = ({a:.4f} − {ma:.4f}) / {sa:.4f} = {ia:.3f}")
    f = GAMMA * iq + (1 - GAMMA) * ia
    print(f"   IFPA = 0,4 × {iq:.3f} + 0,6 × {ia:.3f} = {f:.3f} → цвет {color(f)}")
    auto = compute(df)
    v = auto[(auto.series == "cabbage") & (auto.month == t)].ifpa.iloc[0]
    print(f"   compute() даёт {v:.3f} — {'совпадает' if np.isclose(v, f) else 'НЕ совпадает'}")


if __name__ == "__main__":
    main()
