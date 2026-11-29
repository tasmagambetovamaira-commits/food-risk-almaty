"""
D4. Балансы ресурсов и использования овощей (data/raw/balance/, скачаны src/download_balance.py).

Источники → source:
  bns            БНС, баланс картофеля 2021–2025 (лист 6), тыс. тонн → тонны
  moa            МСХ РК, gov.kz «Прогноз балансов лука репчатого и картофеля», 4 выпуска 2025 г., тонны
  moa_secondary  тот же выпуск МСХ от 29.10.2026 — перепечатка gurk.kz (оригинал на gov.kz не найден)
  trade          БНС, экспорт и импорт по ТН ВЭД 4 знака (0701, 0703, 0704, 0706), 2015–2025, тонны
  faostat        FAOSTAT Food Balances, Казахстан, 2010–2024, тыс. тонн → тонны (только для сравнения)
  own_calc       упрощённый баланс капусты и моркови: производство (D3) + импорт − экспорт − потери

Все версии МСХ хранятся (столбец published — дата публикации): это «винтажи» прогноза.
У МСХ «Потери (x%) и производственное потребление (y%)» — одна строка; делим её пропорционально x : y
на losses и feed_seed_processing. МСХ считает «потребление населением» = производство + импорт − экспорт,
БЕЗ вычета потерь (см. методологические пояснения на странице) — поэтому баланс МСХ с потерями не сходится.
year — календарный год урожая; season — маркетинговый год (у МСХ «МГ»; у БНС и FAOSTAT пусто).
status: final — окончательные данные; estimate — оценка; forecast — помечено в публикации как прогноз.
Сверка по 2025 и январю–сентябрю 2026 (БНС «Ресурсы и использование отдельных видов продукции»,
экспорт/импорт капусты, моркови, лука, картофеля) печатается, в CSV не входит.

Результат: data/processed/veg_balance_annual.csv — year, season, crop, item, value_t, source, status,
published, comment; data/processed/veg_loss_rates.csv — crop, loss_rate, processing_rate, source, status, comment;
data/processed/per_capita_for_calc.csv — crop, kg_per_year, year, source, method, comment: по одной строке на
овощ, единственный файл, который читает калькулятор (выбор источников — DECISIONS D08).
Запуск: python src/prepare_balance.py

AI-assisted: see AI_USE entry A22; reviewed and tested by Майра, Айтуар.
"""

import re
import sys
from datetime import date
from html import unescape
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path("data/raw/balance")
OUT = Path("data/processed/veg_balance_annual.csv")
RATES_OUT = Path("data/processed/veg_loss_rates.csv")
CALC_OUT = Path("data/processed/per_capita_for_calc.csv")   # единственный файл, который читает калькулятор
CALC_YEAR = 2025
HARVEST = Path("data/processed/harvest_annual.csv")
MONTHS = {m: i for i, m in enumerate(["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
                                      "сентября", "октября", "ноября", "декабря"], 1)}

CROP_OF = {  # названия в источниках → crop-код (таблица соответствия печатается в конце)
    "Картофель и продукты его переработки": "potato", "лук репчатый": "onion", "картофель": "potato",
    "0701 Картофель свежий или охлажденный": "potato",
    "0703 Лук репчатый, лук шалот, чеснок, лук-порей и прочие луковичные овощи": "onion",
    "0704 Капуста кочанная, капуста цветная, кольраби, капуста листовая": "cabbage",
    "0706 Морковь, репа, свекла столовая, козлобородник, сельдерей корневой, редис": "carrot",
    "Potatoes and products": "potato", "Onions": "onion", "Vegetables, other": "vegetables_other",
    "Капуста": "cabbage", "Белокочанная капуста": "cabbage_white", "Морковь столовая": "carrot",
    "Лук репчатый": "onion", "Картофель": "potato",
    "Капуста (D3)": "cabbage", "Морковь столовая (D3)": "carrot", "Лук репчатый (D3)": "onion",
}
TRADE_CODES = {"0701": "potato", "0703": "onion", "0704": "cabbage", "0706": "carrot"}
TRADE_NOTE = {"0703": "0703 включает чеснок, лук-порей, шалот",
              "0704": "импорт/экспорт завышены: 0704 включает цветную капусту и кольраби",
              "0706": "импорт/экспорт завышены: 0706 включает свёклу, редис, сельдерей"}
# Ставки потерь и производственного потребления: МСХ (коэффициенты ФАО) и наши допущения
RATES = [
    ("onion", 0.07, 0.05, "moa", "published", "коэффициенты ФАО по данным МСХ: усушка, повреждения, порча при хранении"),
    ("potato", 0.10, 0.12, "moa", "published", "коэффициенты ФАО по данным МСХ: гниение, механические повреждения, усушка"),
    ("carrot", 0.10, None, "own", "assumption", "как картофель: корнеплод, сходные потери при хранении (гниль, усушка)"),
    ("cabbage", 0.07, None, "own", "assumption", "как лук: кочанная капуста при правильном хранении теряет меньше корнеплодов"),
]


def num(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("\xa0", "").replace(" ", "").replace(",", ".")
    if s in {"", "-", "–", "...", "…", "х", "x", "X", "Х"}:
        return np.nan
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        raise ValueError(f"не число: {v!r}")
    return float(s)


def moa_cell(c):
    """Ячейка МСХ: «1 113 998» → (1113998, ''); «150 275 (342 185)» → (150275, 'в скобках 342 185');
    «(192 802)» → (192802, 'значение в скобках') — смысл скобок в выпуске июля 2025 не пояснён."""
    c = c.replace("\xa0", " ").strip()
    m = re.fullmatch(r"([\d ,]+?)\s*\(([\d ,]+)\s*\)", c)
    if m:
        return num(m.group(1)), f"в скобках в источнике также {m.group(2).strip()}"
    m = re.fullmatch(r"\(([\d ,]+)\s*\)", c)
    if m:
        return num(m.group(1)), "значение в источнике в скобках (смысл скобок не пояснён)"
    return num(c), ""


def row(rows, year, crop, item, value, source, status, published="", season="", comment=""):
    rows.append(dict(year=year, season=season, crop=crop, item=item, value_t=value, source=source,
                     status=status, published=published, comment=comment))


# ------------------------------------------------------------------ БНС, баланс картофеля
def read_bns(rows):
    f = RAW / "bns_balance_potato_2021-2025.xlsx"
    df = pd.read_excel(f, sheet_name="6", header=None, dtype=object, engine="calamine")
    title = str(df.iat[1, 0]).strip()
    unit = " ".join(str(v) for v in df.iloc[:4].values.ravel() if isinstance(v, str))
    k = 1000.0 if "тыс. тонн" in unit else sys.exit(f"{f.name}: не нашёл «тыс. тонн» в шапке")
    yrs = {j: int(v) for j, v in enumerate(df.iloc[3]) if re.fullmatch(r"20\d\d", str(v).strip())}
    items = {"Производство": "production", "Импорт": "import", "Экспорт": "export", "Потери": "losses",
             "Производственное потребление": "feed_seed_processing",
             "Возможное личное потребление населением": "consumption_total",
             "возможное потребление на душу населения, кг/год": "consumption_per_capita_kg",
             "Изменение запасов": "stock_change"}
    pub = date(2026, 8, 28).isoformat()     # дата релиза электронной таблицы на stat.gov.kz
    for i in range(len(df)):
        lab = str(df.iat[i, 0]).strip()
        if lab in items:
            for j, y in yrs.items():
                v = num(df.iat[i, j])
                v = v if items[lab] == "consumption_per_capita_kg" else v * k
                row(rows, y, CROP_OF[re.sub(r"\s+", " ", title.split(". ", 1)[1]).strip()], items[lab], v, "bns",
                    "final", pub, comment="единица источника: тыс. тонн" if items[lab] != "consumption_per_capita_kg" else
                    "кг/год; внутренне не согласовано с личным потреблением и населением; источник не установлен "
                    "(в калькуляторе не используется — см. DECISIONS D08)")
    return title


# ------------------------------------------------------------------ МСХ, выпуски на gov.kz и перепечатка
def read_moa(rows, notes):
    for f in sorted(RAW.glob("moa*_balance_onion_potato_*.html")):
        source = "moa_secondary" if f.name.startswith("moa_secondary") else "moa"
        published = re.search(r"(\d{4}-\d{2}-\d{2})", f.name).group(1)
        html = f.read_text(encoding="utf-8")
        tables = re.findall(r"<table.*?</table>", html, re.S)
        cells_all = []
        for t in tables:
            for tr in re.findall(r"<tr.*?</tr>", t, re.S):
                cells_all.append([unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c))).strip()
                                  for c in re.findall(r"<t[dh].*?</t[dh]>", tr, re.S)])
        crop, rates, header = None, None, None
        for cells in cells_all:
            text = " ".join(cells)
            m = re.search(r"Таблица \d\. Оценка баланса ресурсы-использования (лука репчатого|картофеля)", text)
            if m:
                crop = "onion" if "лук" in m.group(1) else "potato"
                continue
            if "Экспорт" in text and "Производство" in text:
                pr = re.search(r"Потери \((\d+)%\) и производственное потребление \((\d+)%\)", text)
                if not pr:
                    sys.exit(f"{f.name}: нет процентов потерь в шапке")
                rates = (int(pr.group(1)) / 100, int(pr.group(2)) / 100)
                header = [c for c in cells if c]
                continue
            if crop and header and cells and re.fullmatch(r"20\d\d(/\d\d)?\**", cells[0]):
                y = int(cells[0][:4])
                season = re.match(r"20\d\d/\d\d", cells[0])
                season = season.group(0) if season else ""        # июль 2025 — маркетинговый год сентябрь–август
                parsed = [moa_cell(c) for c in cells[1:] if c != ""]
                vals = [v for v, _ in parsed]
                alts = [a for _, a in parsed]
                names = [h for h in header if not re.fullmatch(r"МГ", h)]
                if len(vals) != len(names):
                    sys.exit(f"{f.name}: {y} {crop}: {len(vals)} значений на {len(names)} столбцов")
                d = dict(zip(names, vals))
                alt = dict(zip(names, alts))
                get = lambda pat: next(v for n, v in d.items() if re.search(pat, n))
                prod = get(r"^Производство")
                lp = get(r"^Потери")
                share = rates[0] / sum(rates)
                dev = lp / (prod * sum(rates)) - 1
                cm = (f"потери и произв. потребление одной строкой ({rates[0]:.0%} + {rates[1]:.0%}): "
                      f"разделено пропорционально {rates[0]:.0%}:{rates[1]:.0%}")
                if abs(dev) > 0.005:
                    cm += f"; строка МСХ отличается от {sum(rates):.0%} производства на {dev:+.1%}"
                status = "estimate"
                galt = lambda pat: next(a for n, a in alt.items() if re.search(pat, n))
                for item, v, pat in [("export", get(r"^Экспорт"), r"^Экспорт"), ("import", get(r"^Импорт"), r"^Импорт"),
                                     ("production", prod, r"^Производство"), ("losses", lp * share, r"^Потери"),
                                     ("feed_seed_processing", lp * (1 - share), r"^Потери"),
                                     ("consumption_total", get(r"^Потребление населением"), r"^Потребление населением"),
                                     ("consumption_per_capita_kg", get(r"на душу"), r"на душу")]:
                    c = [cm] if item in ("losses", "feed_seed_processing") else []
                    if item == "consumption_total":
                        c.append("по методике МСХ = производство + импорт − экспорт (без вычета потерь)")
                    if season:
                        c.append(f"маркетинговый год {season} (сентябрь–август), урожай {y}")
                    if galt(pat):
                        c.append(galt(pat))
                    row(rows, y, crop, item, round(v, 1), source, status, published, season, "; ".join(c))
                notes.setdefault((source, published), {}).setdefault("rates", {})[crop] = rates
        # прогнозный год — последний в таблице выпуска («*прогнозные оценки»)
        mine = [r for r in rows if r["published"] == published and r["source"] == source]
        last = max(r["year"] for r in mine)
        for r in mine:
            if r["year"] == last:
                r["status"] = "forecast"
        txt = unescape(re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", html, flags=re.S)))
        pm = re.search(r"Численность населения ([^0-9]{0,30}?)(\d{1,2} )?([а-я]+ )?(20\d\d)\s*-\s*(\d[\d\s]{6,14}\d)", txt)   # числа с \xa0 и пробелами
        if pm:
            pop = num(re.sub(r"\s", "", pm.group(5)))
            ref = re.sub(r"\s+", " ", pm.group(0).split("-")[0]).strip()
            for crop in ("onion", "potato"):
                row(rows, int(pm.group(4)), crop, "population", pop, source, "final", published, "",
                    f"«{ref}» — из примечания к таблице МСХ; человек")
        notes[(source, published)]["years"] = sorted({r["year"] for r in mine})


# ------------------------------------------------------------------ БНС, внешняя торговля (4 знака)
def read_trade(rows):
    f = RAW / "bns_trade_plants_hs4_2015-2026m09.xls"
    df = pd.read_excel(f, sheet_name="РК", header=None, dtype=object, engine="calamine")
    yrs = {j: int(str(v)) for j, v in enumerate(df.iloc[3]) if re.fullmatch(r"20\d\d", str(v).strip())}
    unit_row = [str(v) for v in df.iloc[5]]
    names = {}
    for i in range(len(df)):
        code = str(df.iat[i, 0]).strip()
        if code in TRADE_CODES:
            names[code] = str(df.iat[i, 1]).strip()
            for j, y in yrs.items():
                assert "тонн" in unit_row[j] and "тонн" in unit_row[j + 2], f"{f.name}: не тонны в {y}"
                for item, jj in (("export", j), ("import", j + 2)):
                    row(rows, y, TRADE_CODES[code], item, num(df.iat[i, jj]), "trade", "final", "2026-11-16",
                        comment=f"ТН ВЭД {code}" + (f"; {TRADE_NOTE[code]}" if code in TRADE_NOTE else ""))
    jansep = {}
    for code in TRADE_CODES:
        i = next(i for i in range(len(df)) if str(df.iat[i, 0]).strip() == code)
        for label in ("январь-сентябрь 2025 года", "январь-сентябрь 2026 года"):
            j = next(j for j, v in enumerate(df.iloc[3]) if str(v).strip().rstrip("*") == label)   # «…2026 года*» — предварительные
            jansep[(TRADE_CODES[code], label[-9:-5])] = (num(df.iat[i, j + 2]), num(df.iat[i, j]))   # импорт, экспорт
    return names, jansep


# ------------------------------------------------------------------ БНС, ресурсы и использование (янв–сен)
def read_a2():
    f = RAW / "bns_balance_resources_use_2025-2026m09.xlsx"
    df = pd.read_excel(f, sheet_name="2", header=None, dtype=object, engine="calamine")
    out, cur = {}, None
    for i in range(len(df)):
        lab = str(df.iat[i, 0]).strip()
        m = re.fullmatch(r"(Капуста|Белокочанная капуста|Морковь столовая|Лук репчатый|Картофель), тонн?а?", lab)
        if m:
            cur = CROP_OF[m.group(1)]; continue
        if cur and lab in ("Импорт", "Экспорт"):
            out[(cur, "2026", lab)] = num(df.iat[i, 4])      # январь–сентябрь 2026
            out[(cur, "2025", lab)] = num(df.iat[i, 6])      # январь–сентябрь 2025
            if lab == "Экспорт":
                cur = None
    return out


# ------------------------------------------------------------------ FAOSTAT
def read_fao(rows):
    f = next(RAW.glob("faostat_fbs_kaz_*.csv"))
    df = pd.read_csv(f)
    el = {"Production": "production", "Import quantity": "import", "Export quantity": "export", "Losses": "losses",
          "Stock Variation": "stock_change", "Food": "consumption_total",
          "Food supply quantity (kg/capita/yr)": "consumption_per_capita_kg"}
    fsp = {"Feed", "Seed", "Processing"}
    years = [int(c[1:]) for c in df.columns if re.fullmatch(r"Y\d{4}", c)]
    for item_name in ("Potatoes and products", "Onions", "Vegetables, other"):
        sub = df[df.Item == item_name]
        for y in years:
            col, fcol = f"Y{y}", f"Y{y}F"
            for _, r in sub.iterrows():
                if r.Element in el and pd.notna(r[col]):
                    v = float(r[col]) * (1 if r.Unit == "kg/cap" else 1000)
                    row(rows, y, CROP_OF[item_name], el[r.Element], v, "faostat",
                        "final" if r[fcol] in ("A",) else "estimate", "",
                        comment=f"FAOSTAT {item_name}; флаг {r[fcol]}; единица источника {r.Unit}")
            s = sub[sub.Element.isin(fsp)][col].astype(float)
            if s.notna().any():
                row(rows, y, CROP_OF[item_name], "feed_seed_processing", s.sum() * 1000, "faostat", "estimate", "",
                    comment=f"FAOSTAT {item_name}: Feed + Seed + Processing")
    pop = df[(df.Item == "Population")]
    for y in years:
        v = pop[f"Y{y}"].astype(float)
        if v.notna().any():
            row(rows, y, "all", "population", float(v.iloc[0]) * 1000, "faostat", "estimate", "",
                comment="FAOSTAT Total Population - Both sexes; человек")


# ------------------------------------------------------------------ свой упрощённый баланс капусты и моркови
def own_calc(rows):
    if not HARVEST.exists():
        print("нет data/processed/harvest_annual.csv — упрощённый баланс не считается")
        return
    h = pd.read_csv(HARVEST)
    h = h[(h.region == "Республика Казахстан") & h.crop.isin(["Капуста", "Морковь столовая"])]
    df = pd.DataFrame(rows)
    tr = df[df.source == "trade"]
    popu = df[(df.source == "faostat") & (df.item == "population")].set_index("year").value_t
    rate = {c: lr for c, lr, *_ in RATES}
    for r in h.itertuples():
        crop = "cabbage" if r.crop == "Капуста" else "carrot"
        t = tr[(tr.year == r.year) & (tr.crop == crop)].set_index("item").value_t
        if not {"import", "export"} <= set(t.index):
            continue
        losses = r.harvest_t * rate[crop]
        cons = r.harvest_t + t["import"] - t["export"] - losses
        code = "0704" if crop == "cabbage" else "0706"
        base = f"D3 производство + импорт − экспорт − потери ({rate[crop]:.0%}, допущение); {TRADE_NOTE[code]}"
        if r.year < 2023:
            base += "; производство до спецпересмотра 2023 — несопоставимо с 2023+"
        for item, v in [("production", r.harvest_t), ("import", t["import"]), ("export", t["export"]),
                        ("losses", losses), ("consumption_total", cons)]:
            row(rows, int(r.year), crop, item, round(v, 1), "own_calc", "estimate", "", "", base)
        pop = popu.get(r.year, np.nan)
        pc_comment = base + "; население — FAOSTAT"
        if np.isnan(pop):
            m = df[(df.source.isin(["moa", "moa_secondary"])) & (df.item == "population") & (df.year == r.year)]
            m = m.sort_values("published", ascending=False)          # самый свежий выпуск МСХ за этот год
            if len(m):
                pop, pc_comment = m.value_t.iloc[0], base + f"; население — МСХ ({m.comment.iloc[0][:40]}…)"
        if not np.isnan(pop):
            row(rows, int(r.year), crop, "consumption_per_capita_kg", round(cons / pop * 1000, 1), "own_calc",
                "estimate", "", "", pc_comment)


def per_capita_for_calc(df):
    """По одной строке на овощ (решения DECISIONS D08):
    картофель — БНС «личное потребление» / население (не «на душу» БНС); лук — МСХ, выпуск 29.10.2026
    (потери уже вычтены); капуста и морковь — наш упрощённый баланс."""
    sp = lambda x: f"{x:,.0f}".replace(",", " ")      # 926 941

    def pop(year):
        m = df[(df.item == "population") & (df.year == year) & df.source.isin(["moa", "moa_secondary"])]
        m = m.sort_values("published", ascending=False).iloc[0]
        return m.value_t, f"население {sp(m.value_t)} — МСХ, выпуск {m.published}"

    out = []
    c = df[(df.source == "bns") & (df.crop == "potato") & (df.item == "consumption_total") & (df.year == CALC_YEAR)]
    n, ptxt = pop(CALC_YEAR)
    out.append(("potato", round(c.value_t.iloc[0] / n * 1000, 1), CALC_YEAR, "bns",
                "личное потребление / население",
                f"БНС «возможное личное потребление населением» {sp(c.value_t.iloc[0])} т; {ptxt}; "
                "значение БНС «на душу» (103,7 кг) не используется — внутренне не согласовано; FAOSTAT 2022–2024: 46–48 кг"))
    o = df[(df.source == "moa_secondary") & (df.published == "2026-10-29") & (df.crop == "onion")
           & (df.item == "consumption_per_capita_kg") & (df.year == CALC_YEAR)]
    out.append(("onion", o.value_t.iloc[0], CALC_YEAR, "moa_secondary", "таблица МСХ «потребление на душу»",
                "выпуск МСХ 29.10.2026 (перепечатка gurk.kz; оригинал на gov.kz не найден): потери и произв. "
                "потребление уже вычтены; старые выпуски МСХ считают потребление без вычета потерь"))
    for crop in ("cabbage", "carrot"):
        r = df[(df.source == "own_calc") & (df.crop == crop) & (df.item == "consumption_per_capita_kg") & (df.year == CALC_YEAR)]
        out.append((crop, r.value_t.iloc[0], CALC_YEAR, "own_calc",
                    "(производство D3 + импорт − экспорт − потери) / население", r.comment.iloc[0]))
    res = pd.DataFrame(out, columns=["crop", "kg_per_year", "year", "source", "method", "comment"])
    res.to_csv(CALC_OUT, index=False)
    print(f"\nOK: {CALC_OUT}")
    print(res[["crop", "kg_per_year", "year", "source", "method"]].to_string(index=False))


def main():
    rows, notes = [], {}
    try:
        bns_title = read_bns(rows)
        read_moa(rows, notes)
        trade_names, jansep = read_trade(rows)
        a2 = read_a2()
        read_fao(rows)
    except (ValueError, StopIteration, AssertionError) as e:
        sys.exit(f"ОШИБКА: {e}")
    own_calc(rows)
    df = pd.DataFrame(rows)
    df["value_t"] = df.value_t.astype(float).round(1)
    dup = df.duplicated(["year", "crop", "item", "source", "published"], keep=False)
    if dup.any():
        sys.exit(f"дубли:\n{df[dup].head()}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df = df.sort_values(["crop", "item", "year", "source", "published"])
    df.to_csv(OUT, index=False)
    pd.DataFrame(RATES, columns=["crop", "loss_rate", "processing_rate", "source", "status", "comment"]).to_csv(RATES_OUT, index=False)
    print(f"OK: {OUT} — {len(df)} строк; по источникам {df.source.value_counts().to_dict()}")
    print(f"OK: {RATES_OUT}")
    per_capita_for_calc(df)
    for (src, pub), n in sorted(notes.items(), key=lambda kv: kv[0][1]):
        print(f"  МСХ {src} {pub}: годы {n['years']}, ставки {n['rates']}")

    # ---------- таблица соответствия названий
    print("\nСоответствие названий → crop:")
    print(f"  bns:     «{bns_title}» → potato")
    for code, nm in trade_names.items():
        print(f"  trade:   «{nm[:70]}» → {TRADE_CODES[code]}")
    print("  moa:     «лук репчатый» → onion, «картофель» → potato")
    print("  faostat: «Potatoes and products» → potato, «Onions» → onion, «Vegetables, other» → vegetables_other")
    print("  а2:      «Капуста» → cabbage, «Белокочанная капуста» → cabbage_white, «Морковь столовая» → carrot,")
    print("           «Лук репчатый» → onion, «Картофель» → potato (только сверка, в CSV нет)")
    print("  own_calc: D3 «Капуста» → cabbage, «Морковь столовая» → carrot")
    checks(df, jansep, a2)


def checks(df, jansep, a2):
    P = lambda **kw: df[np.logical_and.reduce([df[k] == v for k, v in kw.items()])]
    print("\n=== Проверка 1: баланс сходится (ресурсы ≈ использование, ≤ 1%)")
    for src in ["bns", "moa", "moa_secondary", "faostat", "own_calc"]:
        for (crop, pub), g in df[df.source == src].groupby(["crop", "published"]):
            w = g.pivot_table(index="year", columns="item", values="value_t", aggfunc="first")
            need = {"production", "import", "export", "consumption_total"}
            if not need <= set(w.columns):
                continue
            col = lambda c: w[c].fillna(0) if c in w else 0
            res = w.production + w["import"] - col("stock_change")
            use = w.export + col("losses") + col("feed_seed_processing") + w.consumption_total
            if src == "faostat":
                continue   # у FAOSTAT есть ещё Other uses и Residuals — сверяем отдельно ниже
            gap = ((use - res) / res * 100).round(1)
            bad = gap[gap.abs() > 1]
            tag = f"{src} {crop}" + (f" ({pub})" if pub else "")
            print(f"  {tag}: " + ("сходится во всех годах" if bad.empty else
                  "НЕ сходится: " + ", ".join(f"{y}: {v:+.1f}%" for y, v in bad.items())))
    print("\n=== Проверка 2: производство картофеля и лука против D3 (±5%)")
    if HARVEST.exists():
        h = pd.read_csv(HARVEST)
        h = h[(h.region == "Республика Казахстан") & h.crop.isin(["Картофель", "Лук репчатый"])]
        d3 = {("potato" if r.crop == "Картофель" else "onion", r.year): r.harvest_t for r in h.itertuples()}
        for src in ["bns", "moa", "moa_secondary", "faostat"]:
            out = []
            for r in P(source=src, item="production").itertuples():
                if (r.crop, r.year) in d3 and r.status != "forecast":
                    diff = (r.value_t / d3[(r.crop, r.year)] - 1) * 100
                    if abs(diff) > 5:
                        out.append(f"{r.crop} {r.year}{' (' + r.published + ')' if r.published else ''}: "
                                   f"{r.value_t / 1e3:,.0f} против D3 {d3[(r.crop, r.year)] / 1e3:,.0f} тыс. т ({diff:+.1f}%)")
            print(f"  {src}: " + ("совпадает ±5% во всех годах" if not out else "\n    ".join([""] + out)))
    print("\n=== Проверка 3: потребление на человека, кг/год (картофель 50–200, лук 20–70, капуста 20–80, морковь 10–50)")
    lim = {"potato": (50, 200), "onion": (20, 70), "cabbage": (20, 80), "carrot": (10, 50)}
    for r in df[(df.item == "consumption_per_capita_kg") & df.crop.isin(lim)].itertuples():
        lo, hi = lim[r.crop]
        if not lo <= r.value_t <= hi:
            print(f"  ВНЕ: {r.source} {r.crop} {r.year} {r.published}: {r.value_t} кг")
    pc = df[(df.item == "consumption_per_capita_kg") & df.crop.isin(lim) & (df.year >= 2022)]
    print(pc.pivot_table(index=["crop", "source", "published"], columns="year", values="value_t", aggfunc="first")
          .round(1).to_string())
    print("\n=== Проверка 4: FAOSTAT против БНС/МСХ (расхождение > 20%)")
    fao = P(source="faostat").set_index(["year", "crop", "item"]).value_t
    for src in ["bns", "moa"]:
        for r in P(source=src).itertuples():
            k = (r.year, r.crop, r.item)
            if k in fao.index and r.item in ("production", "import", "export", "consumption_total",
                                              "consumption_per_capita_kg", "losses") and fao[k]:
                d = (r.value_t / fao[k] - 1) * 100
                if abs(d) > 20:
                    print(f"  {src} {r.crop} {r.year} {r.item} ({r.published}): {r.value_t:,.0f} против FAOSTAT {fao[k]:,.0f} ({d:+.0f}%)")
    print("\n=== Сверка торговли за январь–сентябрь: а2 (продукт) против таблицы в (4 знака), тонны")
    for crop in ["cabbage", "carrot", "onion", "potato"]:
        for y in ["2025", "2026"]:
            i4, e4 = jansep[(crop, y)]
            i2, e2 = a2.get((crop, y, "Импорт")), a2.get((crop, y, "Экспорт"))
            print(f"  {crop:8s} янв–сен {y}: импорт а2 {i2:>10,.0f} | 4 знака {i4:>10,.0f} ({(i4 / i2 - 1) * 100:+.0f}%);"
                  f" экспорт а2 {e2:>10,.0f} | 4 знака {e4:>10,.0f} ({(e4 / e2 - 1) * 100:+.0f}%)")
    print("\n=== Рост урожая 2026 к 2025 внутри выпуска МСХ 29.10.2026 (forecast; сравнивать только внутри серии МСХ)")
    s = P(source="moa_secondary", item="production")
    for crop in ["potato", "onion"]:
        v = s[s.crop == crop].set_index("year").value_t
        print(f"  {crop}: 2025 {v[2025]:,.0f} т → 2026 {v[2026]:,.0f} т = {(v[2026] / v[2025] - 1) * 100:+.1f}%")


if __name__ == "__main__":
    main()
