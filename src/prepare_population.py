"""
D6. Численность населения на начало периода (БНС, «Демографическая статистика», КСП 611101).

Источники (data/raw/population/):
  bns_population_annual_2009-2026.xlsx    — динамическая таблица «Численность населения (по годам)», id 6584
                                            (обновлена 11.08.2026), лист «2009-2026»: на 1 января каждого года
  bns_population_monthly_2024-01_2026-10.xlsx — «Численность населения (по месяцам)», id 6589 (обновлена
                                            10.11.2026): на 1-е число каждого месяца 01.2024–10.2026
Для дат, которые есть в обеих таблицах (1 января 2024–2026), берём месячную (более свежий выпуск, значения
уточнены), значение годовой — в comment.

Результат: data/processed/population.csv — date, region, population, comment (РК и г. Алматы).
Запуск: python src/prepare_population.py

AI-assisted: see AI_USE entry A23; reviewed and tested by Майра, Айтуар.
"""

import re
import sys
from pathlib import Path

import pandas as pd

RAW = Path("data/raw/population")
OUT = Path("data/processed/population.csv")
REGIONS = ["Республика Казахстан", "г. Алматы"]
MONTHS = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7, "августа": 8,
          "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12}
CHECKS = {"Республика Казахстан": (20_000_000, 21_000_000), "г. Алматы": (2_200_000, 2_400_000)}


def first_block_rows(d, start):
    """Строки первого блока «Все население» (до «Мужчины»)."""
    out = {}
    for i in range(start, len(d)):
        name = str(d.iat[i, 1]).strip()
        if name in ("Мужчины", "Женщины"):
            break
        if name in REGIONS and name not in out:
            out[name] = i
    return out


def read_annual():
    d = pd.read_excel(RAW / "bns_population_annual_2009-2026.xlsx", sheet_name="2009-2026", header=None,
                      dtype=object, engine="calamine")
    hr = next(i for i in range(8) if sum(bool(re.fullmatch(r"\d{4}\*?", str(v).strip())) for v in d.iloc[i]) > 5)
    yrs = {j: int(str(v).strip()[:4]) for j, v in enumerate(d.iloc[hr]) if re.fullmatch(r"\d{4}\*?", str(v).strip())}
    rows = first_block_rows(d, hr + 1)
    return [(pd.Timestamp(y, 1, 1), reg, int(d.iat[i, j]), "годовая таблица (id 6584, 11.08.2026)")
            for reg, i in rows.items() for j, y in yrs.items() if pd.notna(d.iat[i, j])]


def read_monthly():
    d = pd.read_excel(RAW / "bns_population_monthly_2024-01_2026-10.xlsx", sheet_name="Показатель", header=None,
                      dtype=object, engine="calamine")
    yr, cols = None, {}
    for j in range(2, d.shape[1]):
        if str(d.iat[3, j]).strip() not in ("nan", ""):
            yr = int(str(d.iat[3, j]).strip())
        m = re.fullmatch(r"1 ([а-я]+)", str(d.iat[4, j]).strip())
        if m:
            cols[j] = pd.Timestamp(yr, MONTHS[m.group(1)], 1)
    rows = first_block_rows(d, 5)
    return [(dt, reg, int(d.iat[i, j]), "месячная таблица (id 6589, 10.11.2026)")
            for reg, i in rows.items() for j, dt in cols.items() if pd.notna(d.iat[i, j])]


def main():
    try:
        a = pd.DataFrame(read_annual(), columns=["date", "region", "population", "comment"])
        m = pd.DataFrame(read_monthly(), columns=a.columns)
    except (StopIteration, ValueError, KeyError) as e:
        sys.exit(f"ОШИБКА разбора: {e}")
    both = m.merge(a, on=["date", "region"], suffixes=("", "_a"))
    for r in both.itertuples():
        m.loc[(m.date == r.date) & (m.region == r.region), "comment"] += (
            f"; в годовой таблице {r.population_a:,}".replace(",", " ") +
            f" ({(r.population / r.population_a - 1) * 100:+.2f}%)")
    out = pd.concat([a[a.date.dt.year >= 2023].merge(m[["date", "region"]], how="left", indicator=True)
                     .query("_merge == 'left_only'").drop(columns="_merge"), m])
    out = out.sort_values(["region", "date"])
    assert not out.duplicated(["date", "region"]).any(), "дубли (date, region)"
    errs = [f"{r.region} {r.date:%Y-%m-%d}: {r.population:,}" for r in out.itertuples()
            if not CHECKS[r.region][0] <= r.population <= CHECKS[r.region][1] and r.date.year >= 2024]
    out["date"] = out.date.dt.strftime("%Y-%m-%d")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT, index=False)
    print(f"OK: {OUT} — {len(out)} строк, {out.date.min()} … {out.date.max()}")
    key = out[out.date.str.endswith("-01-01") | (out.date == out.date.max())]
    print(key.pivot(index="date", columns="region", values="population").to_string())
    print("Проверка (РК 20–21 млн, Алматы 2,2–2,4 млн, с 2024): " + ("ок" if not errs else "ВНЕ: " + "; ".join(errs)))
    print("1 января 2023 — до проверочного диапазона: РК", a[(a.date == "2023-01-01") & (a.region == REGIONS[0])].population.iloc[0])


if __name__ == "__main__":
    main()
