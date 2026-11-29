"""
D3. Разбор валового сбора БНС (data/raw/harvest/, скачаны src/download_harvest.py).

Источники (см. download_harvest.py):
  А  bns_harvest_potato_vegetables_regions_2004-2025.xls — листы «картофель» и «овощей»: все регионы,
     2004–2025, тыс. тонн → тонны. Основной ряд.
  Б  bns_harvest_area_yield_rk_1990-2025.xlsx — лист «Валовой сбор (РК)», тыс. тонн: только сверка А по РК.
  В  bns_harvest_crops_regions_{2022,2024,2025}.xlsx — лист 7, столбец «Все категории хозяйств», центнеры → тонны:
     морковь, лук, капуста по регионам. Картофель из В сверяется с А и в CSV не дублируется.
  Т  taldau_harvest_701275_{дата}.json — Талдау, показатель 701275, все категории хозяйств, килограммы → тонны:
     картофель, капуста, лук репчатый, морковь столовая, овощи по РК и областям, 2000–2020 (позже в Талдау нет);
     source = taldau_701275, строки хранятся рядом с А (ключ уникальности — year, region, crop, source).
Единица определяется по шапке таблицы («тысяч тонн», «центнеров»), иначе — ошибка.

Разрывы:
  - 2023 — специальный пересмотр БНС учёта КФХ и хозяйств населения (звёздочка у 2023 в А и Б):
    break_before = True у всех рядов за 2023, harvest_yoy за 2023 — пусто (data_audit, п. 2.10);
  - 2022 — разделение областей (Алматинская → + Жетісу, ВКО → + Абай, Карагандинская → + Ұлытау):
    у «материнских» областей break_before = True за 2022 и harvest_yoy пусто — территория другая.
Регионы: region — как в источнике (приведено написание: «г.Нур-Султан» → «г. Астана», «Түркестанская» →
«Туркестанская»). region_harmonized — группа в границах до разделения; для групп добавлены строки-суммы
с merged = True (только для справки; основной анализ — РК).

Результат: data/processed/harvest_annual.csv — year, region, crop, harvest_t, harvest_yoy, status,
break_before, region_harmonized, merged, source.  status = final (2026 — не включаем: окончательные данные
БНС выйдут 29.01.2027).
Запуск: python src/prepare_harvest.py

AI-assisted: see AI_USE entry A21; reviewed and tested by Майра, Айтуар.
"""

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path("data/raw/harvest")
OUT = Path("data/processed/harvest_annual.csv")
A = RAW / "bns_harvest_potato_vegetables_regions_2004-2025.xls"
B = RAW / "bns_harvest_area_yield_rk_1990-2025.xlsx"
V = {2022: RAW / "bns_harvest_crops_regions_2022.xlsx", 2024: RAW / "bns_harvest_crops_regions_2024.xlsx",
     2025: RAW / "bns_harvest_crops_regions_2025.xlsx"}
RK = "Республика Казахстан"
POTATO, VEG = "Картофель", "Овощи (открытый и закрытый грунт)"
A_SHEETS = {"картофель": POTATO, "овощей": VEG}
V_BLOCKS = {r"моркови": "Морковь столовая", r"лука репчатого": "Лук репчатый", r"капусты": "Капуста",
            r"картофеля": POTATO}
# «Овощи» Талдау не берём: другое определение (к ряду А 0,95–1,13 по годам) и в 2011 значения ×1000
# (ошибка единиц в самом «Талдау») — см. data_audit, п. 2.13. В сыром файле они есть.
TALDAU_CROPS = {"Картофель": POTATO, "Капуста": "Капуста", "Лук репчатый": "Лук репчатый",
                "Морковь столовая": "Морковь столовая"}
REVISION_YEAR = 2023
SPLIT_YEAR = 2022
GROUPS = {  # группа в границах до разделения ← области источника
    "Алматинская + Жетісу": ["Алматинская", "Жетісу"],
    "Восточно-Казахстанская + Абай": ["Восточно-Казахстанская", "Абай"],
    "Карагандинская + Ұлытау": ["Карагандинская", "Ұлытау"],
    "Туркестанская + г. Шымкент (ЮКО)": ["Южно-Казахстанская", "Туркестанская", "г. Шымкент"],
}
SPLIT_PARENTS = {"Алматинская": SPLIT_YEAR, "Восточно-Казахстанская": SPLIT_YEAR, "Карагандинская": SPLIT_YEAR}
REGIONS = {RK, "Абай", "Акмолинская", "Актюбинская", "Алматинская", "Атырауская", "Западно-Казахстанская",
           "Жамбылская", "Жетісу", "Карагандинская", "Костанайская", "Кызылординская", "Мангистауская",
           "Павлодарская", "Северо-Казахстанская", "Туркестанская", "Южно-Казахстанская", "Ұлытау",
           "Восточно-Казахстанская", "г. Астана", "г. Алматы", "г. Шымкент"}
UNITS = {"тысяч тонн": 1000.0, "тыс. тонн": 1000.0, "тыс.тонн": 1000.0, "центнеров": 0.1}
EMPTY = {"-", "–", "—", "x", "х", "X", "Х", "...", "…", ""}


def region_name(s):
    s = re.sub(r"\s+", " ", str(s)).strip().rstrip("*")
    s = s.replace("Түркестанская", "Туркестанская")
    s = re.sub(r"^г\.\s*", "г. ", s)
    s = {"г. Нур-Султан": "г. Астана", "г. Нұр-Сұлтан": "г. Астана"}.get(s, s)
    return s if s in REGIONS else None


def num(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace(",", ".")
    if s in EMPTY:
        return np.nan
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        raise ValueError(f"не число: {v!r}")
    return float(s)


def unit_factor(df, where, rows=4):
    txt = " ".join(str(v) for v in df.iloc[:rows].values.ravel() if isinstance(v, str)).lower()
    found = [u for u in UNITS if u in txt]
    if not found:
        raise ValueError(f"{where}: нет единицы измерения в шапке")
    return found[0], UNITS[found[0]]


def read_a():
    rows = []
    for sheet, crop in A_SHEETS.items():
        df = pd.read_excel(A, sheet_name=sheet, header=None, dtype=object, engine="calamine")
        unit, k = unit_factor(df, f"{A.name} [{sheet}]")
        yr_row = next(i for i in range(6) if sum(bool(re.fullmatch(r"20\d\d\*?", str(v))) for v in df.iloc[i]) >= 10)
        years = {j: int(str(v)[:4]) for j, v in enumerate(df.iloc[yr_row]) if re.fullmatch(r"20\d\d\*?", str(v))}
        for i in range(yr_row + 1, len(df)):
            reg = region_name(df.iat[i, 0])
            if reg is None:
                if isinstance(df.iat[i, 0], str) and len(df.iat[i, 0]) < 40:
                    raise ValueError(f"{A.name} [{sheet}]: неизвестный регион «{df.iat[i, 0]}»")
                continue
            for j, y in years.items():
                rows.append((y, reg, crop, num(df.iat[i, j]) * k, "A"))
        print(f"А [{sheet}]: единица «{unit}», годы {min(years.values())}–{max(years.values())}")
    return rows


def read_v(year, path):
    df = pd.read_excel(path, sheet_name="7", header=None, dtype=object, engine="calamine")
    rows, crop, k, units = [], None, None, set()
    for i in range(len(df)):
        c0 = df.iat[i, 0]
        if isinstance(c0, str) and re.match(r"^\s*7\.[\d.]*\s+Валов", c0):
            crop = next((v for pat, v in V_BLOCKS.items() if re.search(pat, c0) and "защищ" not in c0), None)
            u, k = unit_factor(df.iloc[i:i + 3], f"{path.name} [{c0.strip()[:40]}]", rows=3)
            units.add(u)
            continue
        reg = region_name(c0) if isinstance(c0, str) else None
        if crop and reg:
            rows.append((year, reg, crop, num(df.iat[i, 1]) * k, "V"))
    got = {r[2] for r in rows}
    if got != set(V_BLOCKS.values()):
        raise ValueError(f"{path.name}: не нашёл блоки {set(V_BLOCKS.values()) - got}")
    print(f"В {year}: единица «{', '.join(sorted(units))}», культуры: {', '.join(sorted(got))}")
    return rows


def read_taldau():
    """Талдау, показатель 701275 (ответ API, src/download_taldau.py): килограммы → тонны, годы по date_id «12ГГГГ»."""
    files = sorted(RAW.glob("taldau_harvest_701275_*.json"))
    if not files:
        print("Талдау 701275: файла нет — пропускаю (python src/download_taldau.py --preset harvest_701275)")
        return []
    d = json.loads(files[-1].read_text(encoding="utf-8"))
    if d["request"]["measure"] != 11:
        raise ValueError(f"{files[-1].name}: ожидали единицу 11 (килограмм), а не {d['request']['measure']}")
    rows = []
    for c in d["crops"]:
        crop = TALDAU_CROPS.get(c["crop"])
        if not crop:
            continue
        for r in c["rows"]:
            name = r["row"].strip()
            reg = RK if name == "РЕСПУБЛИКА КАЗАХСТАН" else (
                "г. " + name[2:].strip().title() if name.startswith("Г.") else name.replace(" ОБЛАСТЬ", "").title())
            reg = region_name(reg)
            if reg is None:
                raise ValueError(f"{files[-1].name}: неизвестный регион «{name}»")
            rows.append((int(r["date_id"][2:]), reg, crop, num(r["value"]) / 1000, "taldau_701275"))
    yrs = sorted({r[0] for r in rows})
    print(f"Талдау 701275 ({files[-1].name}): единица «килограмм», годы {yrs[0]}–{yrs[-1]}, "
          f"культуры: {', '.join(sorted({r[2] for r in rows}))}")
    return rows


def read_b_rk():
    df = pd.read_excel(B, sheet_name="Валовой сбор (РК)", header=None, dtype=object, engine="calamine")
    unit, k = unit_factor(df, B.name)
    hdr = next(i for i in range(6) if any("Картофель" in str(v) for v in df.iloc[i]))
    col = {c: next(j for j, v in enumerate(df.iloc[hdr]) if str(v).startswith(c)) for c in ("Картофель", "Овощи")}
    out = {}
    for i in range(hdr + 1, len(df)):
        m = re.fullmatch(r"(\d{4})\*?", str(df.iat[i, 0]).strip())
        if m:
            out[(int(m.group(1)), POTATO)] = num(df.iat[i, col["Картофель"]]) * k
            out[(int(m.group(1)), VEG)] = num(df.iat[i, col["Овощи"]]) * k
    print(f"Б: единица «{unit}», годы {min(y for y, _ in out)}–{max(y for y, _ in out)}")
    return out


def add_groups(df):
    """Строки-суммы по группам в границах до разделения (merged = True)."""
    member = {r: g for g, rs in GROUPS.items() for r in rs}
    df["region_harmonized"] = df.region.map(member).fillna(df.region)
    df["merged"] = False
    sums = (df[df.region.isin(member)].groupby(["year", "region_harmonized", "crop", "source"], as_index=False)
            .harvest_t.sum(min_count=1))
    sums["region"] = sums.region_harmonized
    sums["merged"] = True
    return pd.concat([df, sums], ignore_index=True)


def add_yoy_and_breaks(df):
    df = df.sort_values(["source", "region", "crop", "year"]).reset_index(drop=True)
    df["break_before"] = (df.year == REVISION_YEAR) | df.apply(
        lambda r: (not r.merged) and SPLIT_PARENTS.get(r.region) == r.year, axis=1)
    prev = df.groupby(["source", "region", "crop"]).shift(1)
    consecutive = prev.year == df.year - 1
    df["harvest_yoy"] = np.where(consecutive & ~df.break_before & (prev.harvest_t > 0),
                                 (df.harvest_t / prev.harvest_t - 1) * 100, np.nan).round(1)
    return df


def main():
    for p in [A, B, *V.values()]:
        if not p.exists():
            sys.exit(f"Нет {p} — сначала python src/download_harvest.py")
    try:
        a = pd.DataFrame(read_a(), columns=["year", "region", "crop", "harvest_t", "source"])
        v = pd.DataFrame([r for y, p in V.items() for r in read_v(y, p)], columns=a.columns)
        b = read_b_rk()
        tl = pd.DataFrame(read_taldau(), columns=a.columns)
    except ValueError as e:
        sys.exit(f"ОШИБКА: {e}")
    a = a.dropna(subset=["harvest_t"])
    v = v.dropna(subset=["harvest_t"])

    # Сверка: А с Б по РК (все годы), картофель В с А (по регионам)
    ra = a[a.region == RK].set_index(["year", "crop"]).harvest_t
    d = [(y, c, ra[(y, c)], b[(y, c)]) for (y, c) in ra.index if (y, c) in b and abs(ra[(y, c)] - b[(y, c)]) > 1]
    print(f"Сверка А–Б по РК: {sum((y, c) in b for (y, c) in ra.index)} пар, расхождений > 1 т: {len(d)}")
    for x in d[:10]:
        print(f"   {x[0]} {x[1]}: А {x[2]:,.0f} т, Б {x[3]:,.0f} т")
    pv = v[v.crop == POTATO].merge(a[a.crop == POTATO], on=["year", "region", "crop"], suffixes=("_v", "_a"))
    bad = pv[(pv.harvest_t_v - pv.harvest_t_a).abs() > 1]
    print(f"Сверка картофеля В–А по регионам ({sorted(pv.year.unique())}): {len(pv)} пар, расхождений > 1 т: {len(bad)}")
    for r in bad.head(10).itertuples():
        print(f"   {r.year} {r.region}: В {r.harvest_t_v:,.0f} т, А {r.harvest_t_a:,.0f} т")
    v = v[v.crop != POTATO]          # картофель — из А, в CSV не дублируем

    # Сверка Талдау 701275 с А (картофель, овощи) и с В (лук, морковь, капуста — если годы пересекаются)
    tl = tl.dropna(subset=["harvest_t"])
    if len(tl):
        ref = pd.concat([a, v]).replace({"crop": {VEG: "Овощи (Талдау 701275)"}})
        cmp_ = tl.merge(ref, on=["year", "region", "crop"], suffixes=("_t", "_ref"))
        cmp_["diff"] = (cmp_.harvest_t_t / cmp_.harvest_t_ref - 1) * 100
        for crop, g in cmp_.groupby("crop"):
            big = g[g["diff"].abs() > 5]
            print(f"Сверка Талдау–{'/'.join(sorted(g.source_ref.unique()))} «{crop}»: {len(g)} пар "
                  f"{g.year.min()}–{g.year.max()}, расхождений > 5%: {len(big)}")
            for r in big.sort_values("diff", key=abs, ascending=False).head(6).itertuples():
                print(f"   {r.year} {r.region}: Талдау {r.harvest_t_t:,.0f} т, {r.source_ref} {r.harvest_t_ref:,.0f} т ({r.diff:+.1f}%)")
        for crop in sorted(set(tl.crop) - set(cmp_.crop)):
            print(f"Сверка Талдау «{crop}»: общих лет с А/В нет (Талдау {tl[tl.crop == crop].year.min()}–"
                  f"{tl[tl.crop == crop].year.max()}, В — 2022, 2024, 2025)")

    df = add_yoy_and_breaks(add_groups(pd.concat([a, v, tl], ignore_index=True)))
    df["status"] = "final"
    df["harvest_t"] = df.harvest_t.round(1)

    # Проверки
    errs = []
    rk = df[(df.region == RK) & (df.source != "taldau_701275")]
    pot25 = rk[(rk.crop == POTATO) & (rk.year == 2025)].harvest_t.iloc[0]
    onion25 = rk[(rk.crop == "Лук репчатый") & (rk.year == 2025)].harvest_t.iloc[0]
    if not 2.5e6 <= pot25 <= 3.5e6:
        errs.append(f"картофель РК 2025 = {pot25:,.0f} т вне 2,5–3,5 млн т")
    if not 0.8e6 <= onion25 <= 1.2e6:
        errs.append(f"лук РК 2025 = {onion25:,.0f} т вне 0,8–1,2 млн т")
    if df.duplicated(["year", "region", "crop", "source"]).any():
        errs.append("дубли (year, region, crop, source)")
    for c in (POTATO, VEG):
        miss = sorted(set(range(2010, 2026)) - set(rk[rk.crop == c].year))
        if miss:
            errs.append(f"{c}: по РК нет лет {miss}")
    print(f"Проверки: картофель РК 2025 = {pot25 / 1e6:.3f} млн т; лук РК 2025 = {onion25 / 1e6:.3f} млн т")
    if errs:
        sys.exit("ПРОВЕРКИ НЕ ПРОЙДЕНЫ:\n  " + "\n  ".join(errs))

    cols = ["year", "region", "crop", "harvest_t", "harvest_yoy", "status", "break_before",
            "region_harmonized", "merged", "source"]
    df = df[cols].sort_values(["crop", "region", "year"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"OK: {OUT} — {len(df)} строк, годы {df.year.min()}–{df.year.max()}, культур {df.crop.nunique()}, "
          f"регионов {df[~df.merged].region.nunique()} (+{df[df.merged].region.nunique()} групп), "
          f"break_before {int(df.break_before.sum())}")


if __name__ == "__main__":
    main()
