"""
Разбор недельных выпусков БНС «Индекс цен и средние цены на социально-значимые продовольственные
товары» (data/raw/szpt_weekly/, скачаны src/download_szpt.py) — только г. Алматы.

Что берём из каждого файла:
  - лист «Средние цены …» (тенге за кг/литр/десяток) — обычно лист «5», в 9 выпусках на стыке лет — «4»;
  - лист «Индекс цен … (за неделю)», % к прошлой неделе — обычно «4», в тех же 9 выпусках — «3».
  Листы ищем по заголовку, а не по номеру. Столбец — «Алматы» (ищем по шапке).
  Дату берём из заголовка листа цен «по состоянию на …» и сверяем с датой в имени файла.

Очистка значений: сноска в конце числа («2444)» = 244 со сноской 4) отрезается;
«…», «...», «-», «х», «x» → пусто; десятичная запятая → точка.
Названия товаров приводятся к единому списку через ITEM_MAP (см. ниже), сноски в названиях убираются.

Проверки (иначе ошибка): в каждом файле найдены оба листа и все товары списка;
цены картофеля, моркови, лука, капусты в Алматы — 40–600 тг/кг; недельный индекс — 70–150%.

Разрыв корзины (ledger/data_audit.md, п. 2.7): с 08.01.2026 БНС сменил корзину и выборку магазинов.
  - столбец basket: «2022» (выпуски 01.11.2022–30.12.2025) или «2026» (с 08.01.2026); корзина
    определяется по составу файла (есть товары, которых не было до 2026);
  - week_index первой недели новой корзины — пусто: БНС ставит 100,0 всем товарам (заглушка, не рост);
  - price_kzt не меняем, но уровни до и после разрыва НЕсопоставимы: изменение цены между неделями
    разных корзин не считать; рост и сезонные пути — только внутри одной корзины.

Результат: data/processed/szpt_weekly_almaty.csv — date, basket, item, price_kzt, week_index (длинный формат).
Запуск: python src/prepare_szpt.py [--files F1 F2 ...] [--out PATH] [--show-map]

AI-assisted: see AI_USE entry A20; reviewed and tested by Майра, Айтуар.
"""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd


RAW = Path("data/raw/szpt_weekly")
OUT = Path("data/processed/szpt_weekly_almaty.csv")
CITY = "Алматы"

MONTHS = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7,
          "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12}
EMPTY = {"…", "...", "-", "–", "—", "х", "x", "Х", "X", ""}

# Единый список: 19 товаров корзины 2022–2025. Ключ — название из файла после clean_name(),
# значение — (единое название, тип соответствия). С 08.01.2026 БНС сменил корзину:
#   same      — тот же товар, название не менялось или изменилось только оформление;
#   renamed   — то же описание товара, другое название (например, без «(весовые)»);
#   redefined — БНС поменял определение товара: ряд склеен, но на стыке возможен скачок.
ITEM_MAP = {
    "Мука пшеничная первого сорта": ("Мука пшеничная первого сорта", "same"),
    "Хлеб пшеничный из муки первого сорта": ("Хлеб пшеничный из муки первого сорта", "same"),
    "Рожки (весовые)": ("Рожки (весовые)", "same"),
    "Рожки": ("Рожки (весовые)", "redefined"),  # с 2026 без «(весовые)»: цена 301 → 536 тг
    "Рис шлифованный, полированный (весовой)": ("Рис шлифованный, полированный (весовой)", "same"),
    "Рис шлифованный": ("Рис шлифованный, полированный (весовой)", "redefined"),  # без «(весовой)»: 406 → 517 тг
    "Крупа гречневая (весовая)": ("Крупа гречневая (весовая)", "same"),
    "Крупа гречневая": ("Крупа гречневая (весовая)", "redefined"),  # без «(весовая)»: 232 → 376 тг
    "Масло подсолнечное": ("Масло подсолнечное", "same"),
    "Масло сливочное несоленое": ("Масло сливочное несоленое", "same"),
    "Масло сливочное": ("Масло сливочное несоленое", "redefined"),
    "Говядина лопаточно-грудная часть": ("Говядина лопаточно-грудная часть", "same"),
    "Говядина с костями": ("Говядина лопаточно-грудная часть", "redefined"),
    "Мясо кур (бедренная и берцовая кость с прилегающей к ней мякотью)":
        ("Мясо кур (бедро и голень)", "same"),
    "Мясо кур (бедро, голень, окорочка куриные)": ("Мясо кур (бедро и голень)", "renamed"),
    "Молоко пастеризованное 2,5%": ("Молоко пастеризованное", "same"),
    "Молоко (пастеризованное, ультрапастеризованное, стерилизованное от 2,2% до 6% жирности)":
        ("Молоко пастеризованное", "redefined"),
    "Кефир 2,5%": ("Кефир", "same"),
    "Кефир 2-3% жирности": ("Кефир", "redefined"),
    "Творог": ("Творог", "same"),
    "Творог 5-9% жирности": ("Творог", "redefined"),
    "Картофель": ("Картофель", "same"),
    "Морковь": ("Морковь", "same"),
    "Лук репчатый": ("Лук репчатый", "same"),
    "Капуста белокочанная": ("Капуста белокочанная", "same"),
    "Сахар-песок": ("Сахар-песок", "same"),
    "Яйца, 1 категории": ("Яйца, 1 категории (десяток)", "same"),
    "Соль": ("Соль", "same"),
    "Соль, кроме экстра": ("Соль", "redefined"),
}
ITEMS = sorted({v[0] for v in ITEM_MAP.values()})
# Товары, появившиеся только с 2026 года: в единый список не входят (их ряд короче года)
NEW_2026 = {"Баранина, включая бескостную", "Говядина бескостная", "Конина, включая бескостную", "Куры",
            "Мясной фарш", "Огурцы", "Помидоры", "Рыба свежая, охлажденная, мороженая (лещ, карась, судак, карп, сазан)",
            "Сметана", "Сыр твердый, полутвердый", "Чай черный", "Яблоки"}
TOTAL = "Социально-значимые продовольственные товары"
VEG = ["Картофель", "Морковь", "Лук репчатый", "Капуста белокочанная"]
VEG_RANGE = (40, 600)
WEEK_RANGE = (70, 150)
STOP = re.compile(r"Ответственн|Департамент|Директор|Тел\.|№\s*\d|©|Примечани|^\d\)|^\*")


def clean_name(s):
    """Убирает сноски («Рожки (весовые) 2)», «...(весовой)2)») и единицы («, литр», «, десяток»)."""
    s = re.sub(r"\s+", " ", str(s)).strip()
    s = re.sub(r"\s*\d\)$", "", s)
    s = re.sub(r",\s*(литр|десяток)$", "", s)
    return s.strip()


def clean_value(v):
    """Число из ячейки: '2444)' → 244 (сноска 4), '100,3' → 100.3, '…'/'-'/'х' → NaN."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("\xa0", "").replace(" ", "")
    if s in EMPTY:
        return np.nan
    s = s.replace(",", ".")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\d\)", s)  # сноска: последняя цифра перед «)»
    if m:
        s = m.group(1)
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        raise ValueError(f"не число: {v!r}")
    return float(s)


def sheet_date(title):
    m = re.search(r"(?:по состоянию )?на\s+(\d{1,2})\s+([а-я]+)\s+(\d{4})", title)
    if not m or m.group(2) not in MONTHS:
        raise ValueError(f"нет даты «по состоянию на …» в заголовке: {title!r}")
    return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))


def find_sheets(path):
    """{'price': (лист, DataFrame, заголовок), 'week': ...} — по заголовкам листов."""
    found = {"price": [], "week": []}
    sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object, engine="calamine")
    for sh, df in sheets.items():
        if df.empty:
            continue
        title = next((str(v) for v in df.iloc[:3, 0] if isinstance(v, str) and v.strip()), "")
        if title.lstrip().startswith(tuple("0123456789")):
            if "Средние цены" in title:
                found["price"].append((sh, df, title))
            elif "за неделю" in title:
                found["week"].append((sh, df, title))
    for k, v in found.items():
        if len(v) != 1:
            raise ValueError(f"лист «{k}»: найдено {len(v)} подходящих листов")
    return {k: v[0] for k, v in found.items()}


def read_column(df):
    """{исходное название (после clean_name): значение} из столбца «Алматы»."""
    hits = [(i, j) for i in range(min(6, len(df))) for j in range(df.shape[1])
            if isinstance(df.iat[i, j], str) and df.iat[i, j].strip() == CITY]
    if len(hits) != 1:
        raise ValueError(f"столбец «{CITY}» найден {len(hits)} раз")
    r0, c = hits[0]
    out = {}
    for i in range(r0 + 1, len(df)):
        name = df.iat[i, 0]
        if not isinstance(name, str) or not name.strip():
            continue
        if STOP.search(name.strip()):
            break
        key = clean_name(name)
        try:
            out[key] = clean_value(df.iat[i, c])
        except ValueError as e:
            raise ValueError(f"«{key}»: {e}") from None
    return out


def parse_file(path, seen):
    sh = find_sheets(path)
    d = sheet_date(sh["price"][2])
    fname_d = date.fromisoformat(re.search(r"\d{4}-\d{2}-\d{2}", path.name).group())
    if d != fname_d:
        print(f"  ВНИМАНИЕ {path.name}: в заголовке листа {d}, в имени файла {fname_d} — берём заголовок")
    price, week = read_column(sh["price"][1]), read_column(sh["week"][1])
    week.pop(TOTAL, None)
    rows = {}
    for kind, col in [("price_kzt", price), ("week_index", week)]:
        for raw, v in col.items():
            if raw in NEW_2026:
                continue
            if raw not in ITEM_MAP:
                raise ValueError(f"{path.name}: неизвестный товар «{raw}» — добавьте в ITEM_MAP")
            item, how = ITEM_MAP[raw]
            seen.setdefault((raw, item, how), []).append(d)
            if kind in rows.setdefault(item, {}):
                raise ValueError(f"{path.name}: «{item}» встречается дважды ({kind})")
            rows[item][kind] = v
    missing = [i for i in ITEMS if i not in rows or "price_kzt" not in rows[i] or "week_index" not in rows[i]]
    if missing:
        raise ValueError(f"{path.name}: нет товаров {missing}")
    basket = "2026" if NEW_2026 & set(price) else "2022"
    return [{"date": d, "basket": basket, "item": i, **rows[i]} for i in ITEMS]


def mark_basket_breaks(df):
    """week_index первой недели каждой новой корзины → пусто (у БНС там 100,0 = заглушка)."""
    first = df.groupby("basket").date.min()
    for b, d in first.iloc[1:].items() if len(first) > 1 else []:
        m = df.date == d
        if not (df.loc[m, "week_index"] == 100.0).all():
            sys.exit(f"Ожидали 100,0 у всех товаров в первую неделю корзины {b} ({d}) — проверьте выпуск")
        df.loc[m, "week_index"] = np.nan
        print(f"Разрыв корзины: {d} — начало корзины {b}; week_index этой недели обнулён (у БНС 100,0)")
    order = df.drop_duplicates("date").basket.tolist()
    if order != sorted(order):
        sys.exit("Корзины перемешаны по датам — проверьте определение корзины")
    return df


def check(df):
    errs = []
    veg = df[df.item.isin(VEG)]
    bad = veg[(veg.price_kzt < VEG_RANGE[0]) | (veg.price_kzt > VEG_RANGE[1]) | veg.price_kzt.isna()]
    for r in bad.itertuples():
        errs.append(f"{r.date} {r.item}: цена {r.price_kzt} вне {VEG_RANGE[0]}–{VEG_RANGE[1]} тг/кг")
    for r in df[(df.week_index < WEEK_RANGE[0]) | (df.week_index > WEEK_RANGE[1])].itertuples():
        errs.append(f"{r.date} {r.item}: недельный индекс {r.week_index} вне {WEEK_RANGE}")
    if df.duplicated(["date", "item"]).any():
        errs.append("дубликаты (date, item)")
    if errs:
        sys.exit("ПРОВЕРКИ НЕ ПРОЙДЕНЫ:\n  " + "\n  ".join(errs[:50]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="*", type=Path)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--show-map", action="store_true", help="напечатать таблицу соответствия названий")
    a = ap.parse_args()
    files = a.files or sorted(RAW.glob("bns_szpt_weekly_*.xls*"))
    if not files:
        sys.exit(f"Нет файлов в {RAW} — сначала python src/download_szpt.py")

    rows, seen = [], {}
    for f in files:
        try:
            rows += parse_file(f, seen)
        except ValueError as e:
            sys.exit(f"ОШИБКА {f.name}: {e}")
    df = pd.DataFrame(rows).sort_values(["date", "item"]).reset_index(drop=True)
    df = mark_basket_breaks(df)
    check(df)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)

    print(f"OK: {a.out} — {len(files)} файлов, {df.date.nunique()} недель ({df.date.min()} … {df.date.max()}), "
          f"{df.item.nunique()} товаров, {len(df)} строк, корзины {df.groupby('basket').date.nunique().to_dict()}; пустых цен {df.price_kzt.isna().sum()}, "
          f"пустых индексов {df.week_index.isna().sum()}")
    if a.show_map:
        print("\nСоответствие названий (исходное → единое, тип, период):")
        for (raw, item, how), ds in sorted(seen.items(), key=lambda kv: (kv[0][1], min(kv[1]))):
            print(f"  [{how:9s}] {raw!r} → {item!r}  {min(ds)} … {max(ds)}")


if __name__ == "__main__":
    main()
