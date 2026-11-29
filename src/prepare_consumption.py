"""
D5. Потребление основных продуктов питания населением (обследование домашних хозяйств БНС).

Источник: stat.gov.kz, «Статистика уровня жизни» → динамическая таблица «Потребление основных продуктов питания
населением (годовые)», КСП 645101 (обновлена 28.04.2026) → data/raw/consumption/bns_consumption_annual_2001-2025.xlsx.
Один лист — одна группа продуктов; строки — РК и регионы, столбцы — годы 2001–2025.
Единица в шапке — «в среднем на душу, кг»; таблица годовая, т. е. кг на человека в год — пересчёт не нужен
(квартальные/месячные данные умножали бы на 4/12 — здесь их нет). У «Яиц» в шапке тоже «кг», но значения
(≈ 100–200) — это штуки: единица записана в comment. Отдельно капусты, лука и моркови в таблице нет — только
«Овощи» и «Картофель».

Результат: data/processed/consumption_per_capita.csv — period, region, item, kg_per_capita_year, period_type, comment.
Запуск: python src/prepare_consumption.py

AI-assisted: see AI_USE entry A23; reviewed and tested by Майра, Айтуар.
"""

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SRC = Path("data/raw/consumption/bns_consumption_annual_2001-2025.xlsx")
OUT = Path("data/processed/consumption_per_capita.csv")
ITEMS = {"Хлебопродукты и крупяные издели": "bread_cereals", "Мясо и мясопродукты": "meat",
         "Рыба и морепродукты": "fish", "Молоко и молочные продукты": "milk", "Яйца": "eggs",
         "Масла и жиры": "oils_fats", "Фрукты": "fruits", "Овощи": "vegetables_total", "Картофель": "potato",
         "Сахар и кондитерские изделия": "sugar_confectionery"}
REGION_FIX = {"г.Алматы": "г. Алматы", "г.Астана": "г. Астана", "Кзылординская": "Кызылординская",
              "Мангыстауская": "Мангистауская"}
RANGES = {"potato": (30, 150), "vegetables_total": (50, 200)}


def num(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".").replace(" ", "")
    return np.nan if s in {"", "-", "–", "...", "…", "х", "x"} else float(s)


def main():
    if not SRC.exists():
        sys.exit(f"нет {SRC}")
    sheets = pd.read_excel(SRC, sheet_name=None, header=None, dtype=object, engine="calamine")
    rows = []
    for sh, item in ITEMS.items():
        df = sheets[sh]
        head = " ".join(" ".join(str(v).split()) for v in df.iloc[:4].values.ravel() if isinstance(v, str))
        if "в среднем на душу, кг" not in head:
            sys.exit(f"[{sh}]: не нашёл единицу «в среднем на душу, кг» в шапке")
        yr_row = next(i for i in range(8) if sum(bool(re.fullmatch(r"20\d\d", str(v).strip())) for v in df.iloc[i]) >= 10)
        years = {j: int(str(v).strip()) for j, v in enumerate(df.iloc[yr_row]) if re.fullmatch(r"20\d\d", str(v).strip())}
        unit = "штук на человека в год (в шапке «кг», по величине — штуки)" if item == "eggs" else "кг на человека в год"
        for i in range(yr_row + 1, len(df)):
            reg = df.iat[i, 1]
            if not isinstance(reg, str) or not reg.strip():
                continue
            reg = " ".join(reg.split())
            reg = REGION_FIX.get(reg, reg)
            for j, y in years.items():
                v = num(df.iat[i, j])
                if not np.isnan(v):
                    rows.append((y, reg, item, round(v, 3), "year",
                                 f"обследование домашних хозяйств БНС, КСП 645101; исходная единица: «в среднем на душу, кг», "
                                 f"годовая таблица — {unit}"))
    out = pd.DataFrame(rows, columns=["period", "region", "item", "kg_per_capita_year", "period_type", "comment"])
    if out.duplicated(["period", "region", "item"]).any():
        sys.exit("дубли (period, region, item)")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.sort_values(["item", "region", "period"]).to_csv(OUT, index=False)
    print(f"OK: {OUT} — {len(out)} строк, годы {out.period.min()}–{out.period.max()}, регионов {out.region.nunique()}, "
          f"продуктов {out.item.nunique()}")

    p = out.pivot_table(index=["item", "region"], columns="period", values="kg_per_capita_year")
    print("\nКартофель, кг/чел в год (обследование) — 103 или 45?")
    print(p.loc[("potato", "Республика Казахстан"), 2021:2025].round(1).to_string())
    print("\nАлматы против РК, 2023–2025:")
    for item in ("potato", "vegetables_total"):
        a, r = p.loc[(item, "г. Алматы"), 2023:2025], p.loc[(item, "Республика Казахстан"), 2023:2025]
        print(f"  {item}: Алматы {a.round(1).tolist()} | РК {r.round(1).tolist()} | разница "
              f"{((a / r - 1) * 100).round(1).tolist()} %")
    print("  лук, капуста, морковь: в таблице отдельно нет")
    print("\nДиапазоны правдоподобия (РК и г. Алматы, 2016–2025):")
    for item, (lo, hi) in RANGES.items():
        bad = out[(out.item == item) & out.region.isin(["Республика Казахстан", "г. Алматы"]) & (out.period >= 2016)
                  & ~out.kg_per_capita_year.between(lo, hi)]
        print(f"  {item} {lo}–{hi} кг: " + ("все в диапазоне" if bad.empty else bad[["period", "region", "kg_per_capita_year"]].to_string()))


if __name__ == "__main__":
    main()
