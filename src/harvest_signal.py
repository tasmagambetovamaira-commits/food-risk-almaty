"""
Шаг 8, часть B. Урожай как сигнал весеннего роста цен 4 овощей — строго по объявлению D22 (записано и закоммичено
до расчёта, коммит 6b140a6; уточнение — там же).

Прогноз сезона S (январь–апрель, ИПЦ товара, г. Алматы) = прогноз ar1_seasonal + â + b̂·(рост урожая года S−1, %),
где a, b — МНК-регрессия прошлых ошибок ar1 (факт − прогноз) на рост урожая, только по сезонам до S.
Правило: урожай полезен, если b < 0, MAE ниже ar1 и это выполняется в обоих вариантах (основной и «без 2023»).
Основной момент — feb (данные по январь: окончательный урожай БНС выходит в конце января); nov — только для
справки, «подглядывание: урожай ещё не опубликован».
Ошибки ar1 — outputs/decision_value_seasons.csv (шаг 5, сезоны 2015–2026, тот же бэктест, что D1/D18).
Урожай — окончательные данные БНС по РК (data/processed/harvest_annual.csv); картофель: 2021–2022 — пересчёт БНС
по методике спецпересмотра (veg_balance_annual.csv, bns, выпуск 28.08.2026), поэтому рост 2023 считается;
у лука, моркови, капусты данных БНС за 2021 и 2023 нет — роста за 2021–2024 нет (сезоны 2022–2025 выпадают).
Вариант «без 2023»: урожайный год 2023 (сезон 2024) исключён и из оценки, и из проверки.
Минимум прошлых пар для оценки a, b — 5 (наш выбор до расчёта; в объявлении не задан).

Отдельно: ошибки прогноза урожая МСХ по выпускам (винтажи) против окончательных данных БНС; рост урожая 2026 по МСХ.

Выход: outputs/harvest_signal.csv (сводка), outputs/harvest_signal_seasons.csv, outputs/harvest_vintages.csv
Запуск: python src/harvest_signal.py   (после src/decision_value.py)
AI-assisted: see AI_USE entry A31; reviewed and tested by [имена].
"""

from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

from items import ITEMS_RU

OUT = Path("outputs")
HARVEST = Path("data/processed/harvest_annual.csv")
BALANCE = Path("data/processed/veg_balance_annual.csv")
CROPS = {"potato": "Картофель", "onion": "Лук репчатый", "carrot": "Морковь столовая", "cabbage": "Капуста"}
BAL_CROP = {"potato": "potato", "onion": "onion"}
MIN_PAST = 5
MOMENTS = {"feb": "основной", "nov": "справка — подглядывание: урожай ещё не опубликован"}


def harvest_growth():
    """Рост урожая по РК, %, по годам; только окончательные данные БНС; картофель 2021–2022 — пересчёт БНС."""
    h = pd.read_csv(HARVEST)
    h = h[h.region == "Республика Казахстан"].copy()
    # Один ряд на год: приоритет источников как в D3 — таблица A (основная), затем V (тома), затем Талдау 701275
    h["prio"] = h.source.map({"A": 0, "V": 1, "taldau_701275": 2})
    h = h.sort_values("prio").drop_duplicates(["crop", "year"])
    b = pd.read_csv(BALANCE)
    out = {}
    for key, crop in CROPS.items():
        lvl = h[h.crop == crop].set_index("year").harvest_t.sort_index()
        if key == "potato":   # пересчитанные БНС 2021–2022 (сопоставимы с 2023+)
            rec = b[(b.crop == "potato") & (b["item"] == "production") & (b.source == "bns")].set_index("year").value_t
            lvl_rec = lvl.copy()
            for y in (2021, 2022):
                lvl_rec[y] = rec[y]
            g = lvl.pct_change() * 100                       # до 2022 — непересчитанный ряд (внутри сопоставим)
            g[2022] = (rec[2022] / rec[2021] - 1) * 100      # 2022 к 2021 — оба пересчитаны
            g[2023] = (lvl[2023] / rec[2022] - 1) * 100      # 2023 к пересчитанному 2022
        else:
            full = lvl.reindex(range(lvl.index.min(), lvl.index.max() + 1))
            g = full.pct_change(fill_method=None) * 100      # нет года — нет роста (без интерполяции)
        out[key] = g.dropna()
    return out


def rolling(err, hg, drop_years=()):
    """err: Series по сезонам (факт − прогноз ar1); hg: рост урожая по годам. Сезон S ↔ урожай S−1."""
    d = pd.DataFrame({"err": err, "h": hg.reindex(err.index - 1).values}, index=err.index).dropna()
    d = d[~(d.index - 1).isin(drop_years)]
    rows = []
    for s in d.index:
        past = d[d.index < s]
        if len(past) < MIN_PAST:
            continue
        fit = sm.OLS(past.err, sm.add_constant(past.h)).fit()
        adj = fit.params["const"] + fit.params["h"] * d.loc[s, "h"]
        rows.append({"season": s, "harvest_growth": d.loc[s, "h"], "err_ar1": d.loc[s, "err"],
                     "err_harvest": d.loc[s, "err"] - adj, "a": fit.params["const"], "b": fit.params["h"],
                     "b_p": fit.pvalues["h"], "n_past": len(past)})
    return pd.DataFrame(rows), d


def vintages():
    """Прогноз урожая МСХ по выпускам против окончательного БНС (картофель и лук; по капусте, моркови балансов нет)."""
    b = pd.read_csv(BALANCE)
    h = pd.read_csv(HARVEST)
    h = h[h.region == "Республика Казахстан"]
    rows = []
    for key in BAL_CROP:
        m = b[(b.crop == key) & (b["item"] == "production") & b.source.isin(["moa", "moa_secondary"])]
        final = h[h.crop == CROPS[key]].set_index("year").harvest_t
        for r in m.itertuples():
            fin = final.get(r.year, np.nan)
            rows.append({"crop": key, "year": r.year, "published": r.published, "source": r.source, "status": r.status,
                         "moa_t": r.value_t, "bns_final_t": fin,
                         "error_pct": (r.value_t / fin - 1) * 100 if pd.notna(fin) else np.nan})
    return pd.DataFrame(rows).sort_values(["crop", "year", "published"])


def harvest_2026(seasons, hg, summ):
    """Рост урожая 2026 по МСХ (выпуск 29.10.2026, forecast) — к оценке МСХ-2025 и к окончательному БНС-2025.
    Поправка к прогнозу сезона 2027 (момент feb) = â + b̂·рост — только для овощей, полезных по правилу D22;
    a, b — по всем доступным сезонам 2015–2026. Сам прогноз ar1 из февраля 2027 появится после ИПЦ января 2027."""
    b = pd.read_csv(BALANCE)
    h = pd.read_csv(HARVEST)
    h = h[(h.region == "Республика Казахстан")]
    m = b[(b["item"] == "production") & (b.published == "2026-10-29")]
    rows = []
    for key in CROPS:
        useful = bool(summ.query("item == @key and moment == 'feb'").useful_by_rule.iloc[0])
        r = {"item": key, "item_ru": ITEMS_RU[key], "useful_by_rule": useful}
        if key in BAL_CROP:
            f26 = m[(m.crop == key) & (m.year == 2026)].value_t.iloc[0]
            m25 = m[(m.crop == key) & (m.year == 2025)].value_t.iloc[0]
            b25 = h[(h.crop == CROPS[key]) & (h.year == 2025)].harvest_t.iloc[0]
            r.update({"moa_2026_t": f26, "moa_2025_t": m25, "bns_2025_t": b25,
                      "growth_vs_moa2025_pct": (f26 / m25 - 1) * 100, "growth_vs_bns2025_pct": (f26 / b25 - 1) * 100})
        else:
            r["note"] = "прогноза урожая 2026 по овощу нет (балансы МСХ — только картофель и лук)"
        if useful:
            s = seasons[(seasons.series == key) & (seasons.moment == "feb")].set_index("season")
            err = s.actual - s.point
            for var, drop in {"main": (), "no2023": (2023,)}.items():
                d = pd.DataFrame({"err": err, "h": hg[key].reindex(err.index - 1).values}, index=err.index).dropna()
                d = d[~(d.index - 1).isin(drop)]
                fit = sm.OLS(d.err, sm.add_constant(d.h)).fit()
                r.update({f"{var}_a": fit.params["const"], f"{var}_b": fit.params["h"], f"{var}_b_p": fit.pvalues["h"],
                          f"{var}_n": len(d)})
                for g in ("growth_vs_moa2025_pct", "growth_vs_bns2025_pct"):
                    if g in r:
                        r[f"{var}_adj_{g.replace('_pct', '')}_pp"] = fit.params["const"] + fit.params["h"] * r[g]
        else:
            r["equation"] = "не используется (не прошёл правило D22)"
        rows.append(r)
    return pd.DataFrame(rows)


def main():
    seasons = pd.read_csv(OUT / "decision_value_seasons.csv")
    seasons = seasons[seasons.threshold_variant == "T_excl"]
    hg = harvest_growth()
    summ, det = [], []
    for key in CROPS:
        for moment, note in MOMENTS.items():
            s = seasons[(seasons.series == key) & (seasons.moment == moment)].set_index("season")
            err = s.actual - s.point
            res = {}
            for var, drop in {"main": (), "no2023": (2023,)}.items():
                r, d = rolling(err, hg[key], drop)
                if r.empty:
                    res[var] = None
                    continue
                full = sm.OLS(d.err, sm.add_constant(d.h)).fit()   # b на всех доступных сезонах (для справки)
                res[var] = {"n_eval": len(r), "seasons_eval": ", ".join(map(str, r.season)),
                            "b_last": r.b.iloc[-1], "b_p_last": r.b_p.iloc[-1], "b_all": full.params["h"],
                            "b_all_p": full.pvalues["h"], "mae_ar1": r.err_ar1.abs().mean(),
                            "mae_harvest": r.err_harvest.abs().mean()}
                res[var]["ok"] = bool(res[var]["b_last"] < 0 and res[var]["mae_harvest"] < res[var]["mae_ar1"])
                det.append(r.assign(item=key, moment=moment, variant=var))
            useful = all(v is not None and v["ok"] for v in res.values())
            row = {"item": key, "item_ru": ITEMS_RU[key], "moment": moment, "moment_note": note,
                   "useful_by_rule": useful if moment == "feb" else np.nan}
            for var, v in res.items():
                for k, x in (v or {"n_eval": 0}).items():
                    row[f"{var}_{k}"] = x
            summ.append(row)
    summ = pd.DataFrame(summ)
    summ.round(4).to_csv(OUT / "harvest_signal.csv", index=False)
    pd.concat(det, ignore_index=True).round(4).to_csv(OUT / "harvest_signal_seasons.csv", index=False)
    v = vintages()
    v.round(2).to_csv(OUT / "harvest_vintages.csv", index=False)
    h26 = harvest_2026(seasons, hg, summ)
    h26.round(3).to_csv(OUT / "harvest_2026.csv", index=False)
    pd.set_option("display.width", 250)
    print("OK: outputs/harvest_signal.csv, harvest_signal_seasons.csv, harvest_vintages.csv")
    print("Рост урожая по РК (БНС), доступные годы 2014–2025:")
    print(pd.DataFrame({k: g.loc[2014:] for k, g in hg.items()}).round(1).to_string())
    cols = ["item", "moment", "useful_by_rule", "main_n_eval", "main_seasons_eval", "main_b_last", "main_b_p_last",
            "main_mae_ar1", "main_mae_harvest", "no2023_n_eval", "no2023_b_last", "no2023_mae_ar1", "no2023_mae_harvest"]
    print(summ[[c for c in cols if c in summ]].round(3).to_string(index=False))
    print("\nПрогноз урожая МСХ против окончательного БНС:")
    print(v.round(1).to_string(index=False))
    print("\nУрожай 2026 (МСХ, прогноз) и следствие по уравнению D22:")
    print(h26.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
