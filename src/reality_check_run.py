"""
Шаг 10. Reality Check за ноябрь 2026 по протоколу prereg/reality_check_protocol.md (записан до факта).

Запуск:
  python src/reality_check_run.py                          # настоящий разбор (make reality-check)
  python src/reality_check_run.py --dry-run-month 2026-10  # генеральная репетиция на известном октябре

Настоящий разбор:
  a) скачивает ИПЦ «Продовольственные товары» (РК и г. Алматы) существующим кодом (download_taldau.one);
  b) если ноября 2026 в ответе нет — печатает «Ноябрь ещё не опубликован» и ничего не меняет
     (ответ не сохраняется, файлы не пишутся);
  c) если есть — сохраняет новые файлы data/raw/taldau_cpi_<ряд>_almaty_monthly_<дата>.json (существующие не
     перезаписываются), скачивает 4 овоща г. Алматы и сравнивает прошлые месяцы с предыдущим файлом того же ряда;
  c2) скачивает свежие курсы НБРК (src/download_nbk.py → новый data/raw/nbk_rates_rss_<дата>.json); если не вышло —
     курс за месяц «не установлено» (по ручной выгрузке L24 месяц неполный), разбор продолжается;
  d) считает таблицу по протоколу (ошибка, попадание, потеря 3:1, ранг) → outputs/reality_check_nov2026.csv,
     пересмотры → outputs/reality_check_nov2026_revisions.csv, новая версия прогноза сезона рядом с замороженной →
     outputs/reality_check_nov2026_season.csv, сводка → outputs/reality_check_nov2026_summary.json;
  e) пишет черновик prereg/reality_check_postmortem.md (если его ещё нет) с пустыми местами «[ДОПИСАТЬ: …]»;
  f) запускает make update — сайт показывает факт в разделе Reality Check.

Репетиция (--dry-run-month 2026-10): без обращений к сети. Прогнозы на октябрь — по данным до сентября
включительно (как в бэктесте: модели и интервалы из прошлых ошибок считаются на ряде, обрезанном по сентябрь;
наукаст — прогнозы вне выборки из outputs/nowcast_*backtest.csv). Факт и пересмотры — из уже скачанных файлов raw.
Курсы НБРК в репетиции не скачиваются — читаются уже имеющиеся файлы.
Пишет outputs/reality_check_dryrun_oct*.csv / .json; сайт, prereg и черновик разбора не трогает.

Замороженные числа (prereg/reality_check_forecast.csv, outputs/nowcast_*_latest.csv) только читаются.
AI-assisted: see AI_USE entry A33; reviewed and tested by Майра, Айтуар.
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import download_nbk as nbk
import download_taldau as dl
import models
from backtest import FIRST_ORIGIN
from benchmarks import BENCHMARKS, cumulative
from models import MODELS, add_driver_growth
from prepare import COMPARISON, parse_month, to_number
from reality_check import CANDIDATES, past_errors

RAW, OUT = Path("data/raw"), Path("outputs")
FROZEN = Path("prereg/reality_check_forecast.csv")
NOW_LATEST, VEG_LATEST = OUT / "nowcast_latest.csv", OUT / "nowcast_veg_latest.csv"
POSTMORTEM = Path("prereg/reality_check_postmortem.md")
PROTOCOL = "prereg/reality_check_protocol.md"
TARGET_MONTH = pd.Timestamp("2026-11-01")
RK_ROW, ALMATY_ROW = "РЕСПУБЛИКА КАЗАХСТАН", "Г.АЛМАТЫ"
REGION_ROW = {"rk": RK_ROW, "almaty": ALMATY_ROW}
REG_RU = {"rk": "РК", "almaty": "Алматы"}
UNDER = 3                 # потеря 3:1 (prereg §4)
REVISION_MIN = 0.1        # пересмотр — расхождение ≥ 0,1 п.п. (протокол п. 2.6)
FX_TRIGGER = 10.0         # model_card §6: ослабление тенге > 10% за месяц

# Ряды «Талдау» (показатель 703076, «отчетный период к предыдущему периоду»). Коды товаров найдены 30.11.2026
# по дереву разреза 2753: Продукты питания и безалкогольные напитки → Продукты питания → Овощи → …
SERIES = {"food": (dl.CPI_FOOD, "Продовольственные товары"),
          "potato": (4770906, "Картофель"), "onion": (4770887, "Лук репчатый"),
          "carrot": (4770889, "Морковь"), "cabbage": (4770886, "Капуста белокочанная")}
VEG = ["onion", "carrot", "cabbage", "potato"]
MODEL_RU = {"ar1_seasonal": "сезонная авторегрессия", "sarima": "SARIMA", "climatology": "сезонная норма",
            "seasonal_naive": "как год назад", "B0": "наукаст корзины (мост B0)", "bridge": "мост по недельным ценам"}
ROLE = {"ar1_seasonal": "основная, замороженная", "sarima": "второй кандидат", "climatology": "основной бенчмарк",
        "seasonal_naive": "«как сейчас»"}


# ---------------------------------------------------------------- чтение файлов raw
def file_date(p):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
    return m.group(1) if m else ""


def raw_files(key):
    """Все файлы raw ряда key (старые .xls из ручной выгрузки и .json из API), по дате выгрузки."""
    fs = list(RAW.glob(f"taldau_cpi_{key}_monthly_*.xls")) + list(RAW.glob(f"taldau_cpi_{key}_almaty_monthly_*.json"))
    return sorted(fs, key=file_date)


def series_from_json(d, goods_term, region_row, name="ответ API"):
    terms = d["request"]["terms"]
    if dl.CPI_PREV_PERIOD not in terms or goods_term not in terms:
        raise ValueError(f"{name}: не тот фильтр (нужно «к предыдущему периоду» и товар {goods_term}): {terms}")
    rows = [r for r in d["rows"] if r["row"] == region_row]
    s = pd.Series({pd.Timestamp(year=int(r["date_id"][2:]), month=int(r["date_id"][:2]), day=1): to_number(r["value"])
                   for r in rows}, dtype=float).sort_index()
    return (s - 100).round(4)           # индекс к предыдущему месяцу (100,7) -> рост за месяц, %


def series_from_xls(path, region_row):
    raw = pd.read_excel(path, header=None, engine="calamine")
    meta = " ".join(str(v) for v in raw.iloc[:12, 0] if isinstance(v, str))
    if COMPARISON not in meta:
        raise ValueError(f"{path.name}: соотнесение периодов не «к предыдущему периоду»")
    hr = raw.index[raw.iloc[:, 0].astype(str).str.strip() == "Регион"][0]
    months = [parse_month(m) for m in raw.iloc[hr, 1:].dropna()]
    for i in range(hr + 1, len(raw)):
        if str(raw.iloc[i, 0]).strip() == region_row:
            return (pd.Series([to_number(v) for v in raw.iloc[i, 1:len(months) + 1]], index=months, dtype=float) - 100).round(4)
    raise ValueError(f"{path.name}: нет строки {region_row}")


def read_series(path, key, region_row):
    if path.suffix == ".json":
        return series_from_json(json.loads(path.read_text(encoding="utf-8")), SERIES[key][0], region_row, path.name)
    return series_from_xls(path, region_row)


def has_month(s, month):
    return month in s.index and pd.notna(s.get(month))


# ---------------------------------------------------------------- скачивание (только настоящий разбор)
def fetch(key, today):
    """Ответ API для ряда key. Если файл с сегодняшней датой уже есть — читается он, без запросов."""
    path = RAW / f"taldau_cpi_{key}_almaty_monthly_{today}.json"
    if path.exists():
        print(f"  = {path} уже есть — читаю его, без запроса")
        return path, json.loads(path.read_text(encoding="utf-8"))
    goods, name = SERIES[key]
    payload = dl.one(dl.CPI["index"], dl.CPI["period"], dl.CPI["measure"], [dl.RK, dl.CPI_PREV_PERIOD, goods],
                     dl.CPI["dics"], keep_rows={RK_ROW, ALMATY_ROW})
    payload["request"].update(comparison="отчетный период к предыдущему периоду", goods=name, region=ALMATY_ROW)
    return path, payload


# ---------------------------------------------------------------- пересмотры
def revisions(key, new_path, new_series, prev_path, before):
    """Расхождения ≥ 0,1 п.п. между новым и предыдущим файлом ряда по месяцам до before (не включая)."""
    rows, notes = [], []
    for reg, row in REGION_ROW.items():
        if key != "food" and reg == "rk":
            continue
        new = new_series[reg]
        if prev_path is None:
            notes.append({"series": key, "region": reg, "note": "предыдущего файла нет — сравнивать не с чем"})
            continue
        old = read_series(prev_path, key, row)
        common = old.index.intersection(new.index)
        common = common[common < before]
        missing = [m.strftime("%Y-%m") for m in old.index[(old.index < before) & ~old.index.isin(new.index)]]
        d = (new[common] - old[common]).round(4)
        for m in common[(d.abs() >= REVISION_MIN - 1e-9) | (old[common].isna() != new[common].isna())]:
            rows.append({"series": key, "region": reg, "month": m.strftime("%Y-%m"), "old": old[m], "new": new[m],
                         "diff": d[m], "in_2026": m.year == 2026, "old_file": prev_path.name, "new_file": new_path.name})
        notes.append({"series": key, "region": reg, "old_file": prev_path.name, "new_file": new_path.name,
                      "months_compared": len(common), "revised": int(((d.abs() >= REVISION_MIN - 1e-9)).sum()),
                      "missing_in_new": ", ".join(missing)})
    return rows, notes


# ---------------------------------------------------------------- прогнозы
def frozen_forecasts():
    """Настоящий разбор: замороженные числа из файлов, как они записаны."""
    fz = pd.read_csv(FROZEN)
    out = []
    for _, r in fz.iterrows():
        out.append({"block": f"food_{r.region}", "series": "food", "region": r.region, "model": r.model,
                    "point": r.nov2026_point, "lo80": r.nov2026_lo80, "hi80": r.nov2026_hi80,
                    "n_errors": r.n_past_errors, "ranked": True, "source": str(FROZEN)})
    nb = pd.read_csv(NOW_LATEST).query("chosen == True").iloc[0]
    out.append({"block": "food_almaty", "series": "food", "region": "almaty", "model": nb.model,
                "point": nb.point, "lo80": nb.lo80, "hi80": nb.hi80, "n_errors": nb.n_errors, "ranked": False,
                "source": str(NOW_LATEST), "note": "экспериментальный, вне prereg; " + nb.interval_note})
    for _, v in pd.read_csv(VEG_LATEST).iterrows():
        out.append({"block": "veg", "series": v["item"], "region": "almaty", "model": "bridge", "point": v.point,
                    "lo80": v.lo80, "hi80": v.hi80, "n_errors": v.n_errors, "ranked": False,
                    "useful_by_rule": bool(v.useful_by_rule), "source": str(VEG_LATEST),
                    "note": ("мост D19" if v.useful_by_rule else "только для справки (D19)") + "; " + v.interval_note})
    return out


def dryrun_forecasts(month):
    """Репетиция: прогнозы на month по данным до month − 1 включительно (как в бэктесте)."""
    origin = month - pd.offsets.MonthBegin(1)
    base = pd.read_csv("data/processed/monthly.csv", index_col="month", parse_dates=True)
    base = add_driver_growth(base[base.index <= origin])          # ничего после origin
    out = []
    for region, target in [("almaty", "food_almaty"), ("rk", "food_rk")]:
        models.TARGET = target
        for name in CANDIDATES:
            f = MODELS.get(name) or (lambda d, o, h, g=BENCHMARKS[name]: g(d[target], o, h))
            point = f(base, origin, 1).iloc[0]
            e = past_errors(base, target, name, origin)
            out.append({"block": f"food_{region}", "series": "food", "region": region, "model": name,
                        "point": round(point, 2), "lo80": round(point + np.quantile(e, 0.10), 2),
                        "hi80": round(point + np.quantile(e, 0.90), 2), "n_errors": len(e), "ranked": True,
                        "source": f"пересчёт: данные по {origin:%Y-%m} (как src/reality_check.py)"})
    models.TARGET = "food_almaty"
    mstr = month.strftime("%Y-%m")
    bt = pd.read_csv(OUT / "nowcast_backtest.csv").query("model == 'B0'")
    e = bt[bt.month < mstr].error
    p = bt[bt.month == mstr].forecast.iloc[0]
    out.append({"block": "food_almaty", "series": "food", "region": "almaty", "model": "B0", "point": round(p, 4),
                "lo80": round(p + e.quantile(0.10), 4), "hi80": round(p + e.quantile(0.90), 4), "n_errors": len(e),
                "ranked": False, "source": "outputs/nowcast_backtest.csv (вне выборки)",
                "note": "экспериментальный; интервал из ошибок месяцев до " + mstr})
    useful = pd.read_csv(VEG_LATEST).set_index("item").useful_by_rule
    vb = pd.read_csv(OUT / "nowcast_veg_backtest.csv").query("model == 'bridge'")
    for item in VEG:
        g = vb[vb["item"] == item]
        e, p = g[g.month < mstr].error, g[g.month == mstr].forecast.iloc[0]
        out.append({"block": "veg", "series": item, "region": "almaty", "model": "bridge", "point": round(p, 4),
                    "lo80": round(p + e.quantile(0.10), 4), "hi80": round(p + e.quantile(0.90), 4),
                    "n_errors": len(e), "ranked": False, "useful_by_rule": bool(useful[item]),
                    "source": "outputs/nowcast_veg_backtest.csv (вне выборки)",
                    "note": ("мост D19" if useful[item] else "только для справки (D19)") + "; интервал условный"})
    return out


# ---------------------------------------------------------------- критерии протокола (п. 2)
def score(rows, facts):
    t = pd.DataFrame(rows)
    t["fact"] = [facts.get((r.series, r.region), np.nan) for r in t.itertuples()]
    t["error"] = (t.fact - t.point).round(4)
    t["hit"] = (t.lo80 <= t.fact) & (t.fact <= t.hi80)
    t["loss"] = np.where(t.error > 0, UNDER * t.error, -t.error).round(4)
    t["rank_abs"] = t["rank_loss"] = t["rank_ref"] = np.nan
    for b in ["food_almaty", "food_rk"]:
        r = (t.block == b) & t.ranked
        t.loc[r, "rank_abs"] = t.loc[r, "error"].abs().rank(method="min")
        t.loc[r, "rank_loss"] = t.loc[r, "loss"].rank(method="min")
        for i in t.index[(t.block == b) & ~t.ranked]:
            t.loc[i, "rank_ref"] = 1 + (t.loc[r, "error"].abs() < abs(t.loc[i, "error"])).sum()
    t["model_ru"] = t.model.map(MODEL_RU)
    t["series_ru"] = t.series.map(lambda k: SERIES[k][1])
    t["role"] = [ROLE.get(m, "") if b.startswith("food") and rk else "" for m, b, rk in zip(t.model, t.block, t.ranked)]
    cols = ["block", "series", "series_ru", "region", "model", "model_ru", "role", "ranked", "point", "lo80", "hi80",
            "fact", "error", "hit", "loss", "rank_abs", "rank_loss", "rank_ref", "n_errors", "useful_by_rule", "note", "source"]
    for c in cols:
        if c not in t:
            t[c] = np.nan
    return t[cols]


# ---------------------------------------------------------------- прогноз сезона: новая версия (протокол п. 5)
def season_version(y_new, data_through):
    """ar1_seasonal на данных по data_through включительно; осторожная оценка — точка + 75-й процентиль ошибок
    сезонного прогноза с тем же месяцем последних данных (rolling origin, только данные до origin)."""
    base = pd.read_csv("data/processed/monthly.csv", index_col="month", parse_dates=True)
    base = base.reindex(base.index.union(y_new.index[y_new.index <= data_through]))
    common = y_new.index[y_new.index <= data_through]
    base.loc[common, "food_almaty"] = y_new[common]
    base = add_driver_growth(base[base.index <= data_through])
    models.TARGET = "food_almaty"
    y = base["food_almaty"]
    season = data_through.year + 1 if data_through.month >= 5 else data_through.year
    months = pd.date_range(f"{season}-01-01", periods=4, freq="MS")

    def forecast(origin, months):
        h = (months[-1].year - origin.year) * 12 + months[-1].month - origin.month
        fc = models.ar1_seasonal(base, origin, h)
        known = y[months[months <= origin]]
        return cumulative(pd.concat([known, fc[months[months > origin]]]))

    point = forecast(data_through, months)
    errs = []
    for s in range(FIRST_ORIGIN.year + 1, season):
        ms = pd.date_range(f"{s}-01-01", periods=4, freq="MS")
        o = pd.Timestamp(year=s - (season - data_through.year), month=data_through.month, day=1)
        if all(m in y.index and pd.notna(y[m]) for m in ms) and o >= FIRST_ORIGIN:
            errs.append(cumulative(y[ms]) - forecast(o, ms))
    errs = np.array(errs)
    return {"season": f"{season}-01…{season}-04", "data_through": data_through.strftime("%Y-%m"),
            "point": point, "lo80": point + np.quantile(errs, 0.10), "hi80": point + np.quantile(errs, 0.90),
            "q75": point + np.quantile(errs, 0.75), "n_seasons": len(errs)}


# ---------------------------------------------------------------- курс (model_card §6)
def fx_change(month, download_note=None):
    """Изменение среднего курса USD/KZT за месяц к предыдущему (только рабочие дни, как prepare.read_rates).
    Курсы: ручная выгрузка L24 + свежий файл RSS НБРК (src/download_nbk.py), если он есть и сверка совпала."""
    df, files = nbk.read_rates_combined(RAW)
    extra = {"download": download_note} if download_note else {}
    if df is None:
        return {**extra, "status": "не установлено", "note": "файла НБК в data/raw нет"}
    df = df[df.Date.dt.day_of_week < 5]
    last = df.Date.max()
    prev = month - pd.offsets.MonthBegin(1)
    cur_d, prev_d = df[df.Date.dt.to_period("M") == month.to_period("M")], df[df.Date.dt.to_period("M") == prev.to_period("M")]
    full = last >= month + pd.offsets.BMonthEnd(0)              # есть курс за последний рабочий день месяца
    out = {**extra, "file": " + ".join(files), "last_date": last.strftime("%Y-%m-%d")}
    if cur_d.empty or prev_d.empty:
        return {**out, "status": "не установлено", "note": "нет курсов за месяц"}
    ch = (cur_d.usd.mean() / prev_d.usd.mean() - 1) * 100
    if not full:
        return {**out, "status": "не установлено",
                "note": f"месяц неполный (курсы по {last:%d.%m.%Y}); по неполному месяцу: {fmt(ch)}%",
                "partial_change_pct": round(float(ch), 2)}
    return {**out, "status": "есть", "change_pct": round(float(ch), 2), "trigger": bool(ch > FX_TRIGGER)}


# ---------------------------------------------------------------- черновик разбора
def fmt(v, d=2):
    return "—" if pd.isna(v) else f"{v:.{d}f}".replace(".", ",").replace("-", "−")


def postmortem(t, season, frozen_season, rev, notes, fx, summary):
    main = t[(t.block == "food_almaty") & (t.model == "ar1_seasonal")].iloc[0]
    L = [f"# Разбор Reality Check: ноябрь 2026 (черновик)",
         "",
         f"Черновик написан скриптом `src/reality_check_run.py` {date.today():%d.%m.%Y} по протоколу "
         f"[`{PROTOCOL}`](reality_check_protocol.md). Числа — из `outputs/reality_check_nov2026*.csv`. "
         "Выводы пишет команда в местах «[ДОПИСАТЬ: вывод команды]».",
         "",
         "## 1. Факт и главная проверка",
         "",
         f"- Факт (БНС, «Талдау», файл `{summary['files']['food']}`): г. Алматы **{fmt(main.fact, 1)}%**, "
         f"РК {fmt(summary['facts'].get('food_rk'), 1)}%.",
         f"- Замороженный прогноз: **{fmt(main.point)}% [{fmt(main.lo80)}; {fmt(main.hi80)}]**. "
         f"Ошибка {fmt(main.error)} п.п., потеря 3:1 {fmt(main.loss)}, "
         f"**{'внутри' if main.hit else 'вне'} 80%-интервала**.",
         f"- По протоколу (п. 3): {'«согласуется с моделью»' if main.hit else 'разбор причины по списку П1–П5'}.",
         "",
         "## 2. Таблица (протокол, п. 1–2)",
         "",
         "| Ряд | Способ | Прогноз, % | 80%-интервал | Факт, % | Ошибка, п.п. | В интервале | Потеря 3:1 | Место по модулю ошибки (протокол) | Место по потере 3:1 (справочно) |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in t.itertuples():
        reg = REG_RU[r.region]
        rank = fmt(r.rank_abs, 0) if r.ranked else (f"вне ранга (было бы {fmt(r.rank_ref, 0)})" if pd.notna(r.rank_ref) else "—")
        rank_loss = fmt(r.rank_loss, 0) if r.ranked else "—"
        name = r.model_ru + (" — только для справки" if r.block == "veg" and not r.useful_by_rule else "")
        L.append(f"| {r.series_ru}, {reg} | {name} | {fmt(r.point)} | [{fmt(r.lo80)}; {fmt(r.hi80)}] | {fmt(r.fact, 1)} | "
                 f"{fmt(r.error)} | {'да' if r.hit else 'нет'} | {fmt(r.loss)} | {rank} | {rank_loss} |")
    L += ["", "## 3. Пересмотр прошлых месяцев (п. 2.6)", ""]
    for n in notes:
        if "note" in n and "old_file" not in n:
            L.append(f"- {SERIES[n['series']][1]}, {REG_RU[n['region']]}: {n['note']}.")
        else:
            L.append(f"- {SERIES[n['series']][1]}, {REG_RU[n['region']]}: `{n['old_file']}` → `{n['new_file']}`, месяцев сравнено "
                     f"{n['months_compared']}, пересмотрено {n['revised']}" + (f"; нет в новом файле: {n['missing_in_new']}" if n['missing_in_new'] else "") + ".")
    if rev:
        L.append(f"- Пересмотры (≥ 0,1 п.п.): " + "; ".join(f"{SERIES[x['series']][1]}, {REG_RU[x['region']]}, {x['month']}: {fmt(x['old'], 1)} → {fmt(x['new'], 1)}" for x in rev) + ".")
    L += ["", "## 4. Курс (п. 2.7)", "",
          f"- {fx['status']}" + (f": {fmt(fx['change_pct'])}% к октябрю" if fx.get("status") == "есть" else f" — {fx.get('note', '')}") + ".",
          f"- Файлы курсов: {fx.get('file', '—')}" + (f"; {fx['download']}" if fx.get("download") else "") + ".",
          "", "## 5. Разбор причины (п. 3)", "",
          "| # | Причина | Да / нет / не установлено | Чем подтверждается |", "|---|---|---|---|",
          "| П1 | Шок цен на конкретные товары | [ДОПИСАТЬ: вывод команды] | овощи — таблица выше; остальные 7 товаров скриптом не скачиваются: [ДОПИСАТЬ] |",
          "| П2 | Курс | [ДОПИСАТЬ: вывод команды] | п. 4 |",
          "| П3 | Разрыв данных | [ДОПИСАТЬ: вывод команды] | п. 3, сверка с публикацией БНС |",
          f"| П4 | Пересмотр прошлых месяцев | {'да' if rev else 'нет'} (по скрипту) | п. 3 |",
          "| П5 | Ничего из перечисленного | [ДОПИСАТЬ: вывод команды] | — |",
          "", "## 6. Правило обновления (model_card §6)", "",
          f"- Факт выше верхней границы ({fmt(main.hi80)}%): **{'да — пересчёт прогноза сезона' if main.fact > main.hi80 else 'нет'}**.",
          f"- Ослабление тенге > 10% за месяц: **{('да' if fx.get('trigger') else 'нет') if fx.get('status') == 'есть' else 'не установлено'}**.",
          "", "## 7. Прогноз сезона январь–апрель 2027 (п. 5)", "",
          "| Версия | Данные по | Точка, % | Осторожная оценка (q75), % | Порог, % | Выше порога? |", "|---|---|---|---|---|---|",
          f"| замороженная (prereg §5, D1) | 2026-10 | {fmt(frozen_season['point'])} | {fmt(frozen_season['q75'])} | {fmt(summary['threshold'])} | {'да' if frozen_season['q75'] > summary['threshold'] else 'нет'} |",
          f"| после факта ноября | {season['data_through']} | {fmt(season['point'])} | {fmt(season['q75'])} | {fmt(summary['threshold'])} | {'да' if season['q75'] > summary['threshold'] else 'нет'} |",
          "", "Замороженная версия не меняется. Модель, порог и правило решения из одной точки не меняются (протокол п. 4).",
          "", "## 8. Вывод", "", "[ДОПИСАТЬ: вывод команды]", ""]
    return "\n".join(L)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run-month", help="репетиция на известном месяце, например 2026-10")
    ap.add_argument("--no-make", action="store_true", help="не запускать make update после разбора")
    a = ap.parse_args()
    dry = a.dry_run_month is not None
    month = pd.Timestamp(a.dry_run_month + "-01") if dry else TARGET_MONTH
    mon = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"][month.month - 1]
    tag = f"dryrun_{mon}" if dry else f"{mon}{month.year}"                       # dryrun_oct / nov2026
    today = date.today().isoformat()
    print(f"Reality Check {'— РЕПЕТИЦИЯ ' if dry else ''}за {month:%Y-%m} (протокол {PROTOCOL})")

    # a–b. Факт
    new_files, new_series = {}, {}
    if dry:
        for key in SERIES:
            fs = raw_files(key)
            new_files[key] = fs[-1]
            new_series[key] = {reg: read_series(fs[-1], key, row) for reg, row in REGION_ROW.items()
                               if key == "food" or reg == "almaty"}
        print("  факт — из уже скачанных файлов raw, без обращений к сети")
    else:
        path, payload = fetch("food", today)
        s = {reg: series_from_json(payload, SERIES["food"][0], row) for reg, row in REGION_ROW.items()}
        last = max(s["almaty"].dropna().index.max(), s["rk"].dropna().index.max())
        if not (has_month(s["almaty"], month) or has_month(s["rk"], month)):
            print(f"Ноябрь ещё не опубликован: в «Талдау» последний месяц — {last:%Y-%m}. Ничего не изменено "
                  "(ответ не сохранён, файлы не записаны). Ожидаемая публикация — docs/sources/bns_release_calendar.csv.")
            return 0
        if not has_month(s["almaty"], month):
            print(f"  ВНИМАНИЕ: ноябрь есть только по РК — по протоколу (п. 0) главным становится запасной ряд, "
                  "если по Алматы данных не будет до 9.12.2026")
        dl.save(path, payload)
        new_files["food"], new_series["food"] = path, s
        for key in VEG:
            p, pl = fetch(key, today)
            dl.save(p, pl)
            new_files[key] = p
            new_series[key] = {"almaty": series_from_json(pl, SERIES[key][0], ALMATY_ROW)}

    # c. Пересмотры: новый файл против предыдущего файла того же ряда
    rev, notes = [], []
    for key in SERIES:
        prev = [f for f in raw_files(key) if file_date(f) < file_date(new_files[key])]
        r, n = revisions(key, new_files[key], new_series[key], prev[-1] if prev else None, month)
        rev += r
        notes += n
    print(f"  пересмотры прошлых месяцев (≥ {REVISION_MIN} п.п.): {len(rev)}")

    # d. Таблица по протоколу
    facts = {(k, reg): new_series[k][reg].get(month, np.nan) for k in SERIES for reg in new_series[k]}
    rows = dryrun_forecasts(month) if dry else frozen_forecasts()
    t = score(rows, facts)
    t.to_csv(OUT / f"reality_check_{tag}.csv", index=False)
    pd.DataFrame(rev, columns=["series", "region", "month", "old", "new", "diff", "in_2026", "old_file", "new_file"]) \
        .to_csv(OUT / f"reality_check_{tag}_revisions.csv", index=False)

    # прогноз сезона: новая версия рядом с замороженной
    eda = pd.read_csv(OUT / "eda_summary.csv", index_col=0)["value"]
    threshold = round(float(eda["janapr_p75_calm"]), 2)
    fz = pd.read_csv(FROZEN).query("region == 'almaty' and model == 'ar1_seasonal'").iloc[0]
    art = json.loads(Path("model/artifact.json").read_text(encoding="utf-8"))
    frozen_season = {"point": fz.janapr2027_point, "q75": art["decision"]["janapr_q75"]}
    season = season_version(new_series["food"]["almaty"], month)
    sv = pd.DataFrame([
        {"version": "frozen", "version_ru": "замороженная (prereg §5, D1)", "data_through": "2026-10",
         "point": frozen_season["point"], "q75": frozen_season["q75"], "lo80": np.nan, "hi80": np.nan, "n_seasons": np.nan},
        {"version": "after_fact", "version_ru": f"после факта {month:%Y-%m}", **{k: season[k] for k in
         ["data_through", "point", "q75", "lo80", "hi80", "n_seasons"]}}]).round(4)
    sv["threshold"] = threshold
    sv["above_threshold_q75"] = sv.q75 > threshold
    sv.to_csv(OUT / f"reality_check_{tag}_season.csv", index=False)

    note = None
    if not dry:                                     # свежие курсы НБРК; не получилось — «не установлено»
        try:
            nbk.download(RAW, raw=RAW)
        except Exception as e:                      # noqa: BLE001 — любая неудача загрузки не останавливает разбор
            note = f"загрузка курсов НБРК не удалась: {str(e)[:150]}"
            print("  ! " + note)
    fx = fx_change(month, note)
    main_row = t[(t.block == "food_almaty") & (t.model == "ar1_seasonal")].iloc[0]
    summary = {"month": month.strftime("%Y-%m"), "dry_run": dry, "run_date": today, "protocol": PROTOCOL,
               "files": {k: v.name for k, v in new_files.items()},
               "facts": {f"{k}_{reg}": (None if pd.isna(v) else float(v)) for (k, reg), v in facts.items()},
               "threshold": threshold, "revisions": len(rev), "revision_notes": notes, "fx": fx,
               "triggers": {"fact_above_hi80": bool(main_row.fact > main_row.hi80),
                            "fx_weaker_10pct": fx.get("trigger") if fx.get("status") == "есть" else None},
               "season_after_fact": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in season.items()}}
    (OUT / f"reality_check_{tag}_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    show = t[["series_ru", "region", "model_ru", "point", "lo80", "hi80", "fact", "error", "hit", "loss", "rank_abs", "rank_ref"]]
    print(show.to_string(index=False))
    print("\nПрогноз сезона январь–апрель:")
    print(sv[["version_ru", "data_through", "point", "q75", "threshold", "above_threshold_q75"]].to_string(index=False))
    print(f"\nКурс USD/KZT: {fx}")
    print(f"Записано: {OUT}/reality_check_{tag}.csv (+ _revisions, _season, _summary)")
    if dry:
        print("Репетиция: сайт, prereg и черновик разбора не тронуты.")
        return 0

    # e. Черновик разбора
    if POSTMORTEM.exists():
        print(f"  = {POSTMORTEM} уже есть — не перезаписываю (выводы команды)")
    else:
        POSTMORTEM.write_text(postmortem(t, season, frozen_season, rev, notes, fx, summary), encoding="utf-8")
        print(f"  + {POSTMORTEM} — черновик, места «[ДОПИСАТЬ: вывод команды]» заполняет команда")
    # f. Сайт
    if not a.no_make:
        print("make update …")
        return subprocess.call(["make", "update"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
