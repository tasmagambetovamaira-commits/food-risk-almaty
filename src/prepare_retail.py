"""
Разбор месячных средних розничных цен БНС на продовольственные товары по городам РК, 2016–2026
(data/raw/retail_monthly/, скачаны src/download_retail.py).

Макеты файлов (определяются по листам, а не по году):
  T «транспонированный», 2016-01 … 2020-12: листы List4…List15 или 1.1…1.15 (в RAR — bulprod*.xls,
    в 2022-01 — «Б-18-09-М (01 2022).xls»). Строки — города (на казахском), столбцы — тройки
    «прошлый месяц | текущий месяц | индекс, %» по каждому товару; над тройкой — название товара
    «казахский⏎русский», выше — группа «Нан / Хлеб». Берём столбец перед «индекс цен».
  W «таблица», 2021-01 … 2026-10: лист «1». Строки — товары, столбцы — Республика Казахстан и города.
    До 2022-12 (наименование «продовольственные товары») названия товаров: казахский — в первом
    столбце, русский — в последнем; шапка городов — на казахском. С 2022-12 («товары и услуги») —
    только русский, в шапке встречаются переносы и пробелы («Алма⏎ты», «Шым кент»).

Нормализация: города — к единому русскому написанию (CITY_MAP; Нур-Султан → Астана);
товары — к единому списку (ITEM_MAP, таблица соответствия: python src/prepare_retail.py --show-map);
единица — из строки «в тенге за килограмм» и из названия («литр», «десяток», «240 г») → столбец unit.
Значения: «...», «…», «-», «х» → пусто; сноска «2444)» → 244; десятичная запятая → точка.

Проверки: месяц внутри файла = месяц в имени файла; декабрь 2022 из двух наименований совпадает
по всем товарам Алматы; картофель, капуста, лук, морковь в Алматы — 40–600 тг/кг; нет месяцев-дублей.

Результат: data/processed/retail_prices_monthly.csv — month, city, item, price_kzt, unit, break_before.
  break_before = True в первом месяце после смены методики (data_audit, пп. 2.7–2.8): 2021-01 — все товары,
  2026-01 — товары, сменившие название (renamed / redefined). Рост через такой стык не считать
  (в моделях роста — импульсный дамми на месяц разрыва).
  Рядом — data/processed/retail_item_map.csv: таблица соответствия названий со скачком цены на стыке.
Запуск: python src/prepare_retail.py [--files ...] [--out PATH] [--show-map] [--dump-raw PATH]
RAR распаковывается во временную папку через bsdtar с libarchive ≥ 3.6 (переменная BSDTAR,
по умолчанию /opt/anaconda3/bin/bsdtar): системный bsdtar 3.5 на macOS не читает RAR-фильтры.

AI-assisted: see AI_USE entry A20; reviewed and tested by Майра, Айтуар.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path("data/raw/retail_monthly")
OUT = Path("data/processed/retail_prices_monthly.csv")
BSDTAR = os.environ.get("BSDTAR", "/opt/anaconda3/bin/bsdtar" if Path("/opt/anaconda3/bin/bsdtar").exists() else "bsdtar")

KAZ = re.compile(r"[ӘәҒғҚқҢңӨөҰұҮүҺһІі]")
EMPTY = {"…", "...", "-", "–", "—", "х", "x", "Х", "X", ""}
MONTH_GEN = {1: "январ", 2: "феврал", 3: "март", 4: "апрел", 5: "ма[йяе]", 6: "июн", 7: "июл", 8: "август",
             9: "сентябр", 10: "октябр", 11: "ноябр", 12: "декабр"}
RK = "Республика Казахстан"

CITY_MAP = {  # ключ — название после squash(): без пробелов и переносов, в нижнем регистре
    "қазақстанреспубликасы": RK, "республикаказахстан": RK, "республикaказахстан": RK,
    "астана": "Астана", "нұр-сұлтан": "Астана", "нур-султан": "Астана",
    "алматы": "Алматы", "шымкент": "Шымкент", "ақтау": "Актау", "актау": "Актау",
    "ақтөбе": "Актобе", "актобе": "Актобе", "атырау": "Атырау", "жезқазған": "Жезказган", "жезказган": "Жезказган",
    "көкшетау": "Кокшетау", "кокшетау": "Кокшетау", "қарағанды": "Караганда", "караганда": "Караганда",
    "қонаев": "Конаев", "конаев": "Конаев", "қостанай": "Костанай", "костанай": "Костанай",
    "қызылорда": "Кызылорда", "кызылорда": "Кызылорда", "орал": "Уральск", "уральск": "Уральск",
    "өскемен": "Усть-Каменогорск", "усть-каменогорск": "Усть-Каменогорск", "павлодар": "Павлодар",
    "петропавл": "Петропавловск", "петропавловск": "Петропавловск", "семей": "Семей",
    "талдықорған": "Талдыкорган", "талдыкорган": "Талдыкорган", "тараз": "Тараз",
    "түркістан": "Туркестан", "туркестан": "Туркестан",
}
VEG = ["Картофель", "Капуста белокочанная", "Лук репчатый", "Морковь"]
VEG_RANGE = (40, 600)


# ---------------------------------------------------------------- общие помощники
def squash(s):
    """«Алма⏎ты», «Шым кент», «Усть...Каменогорск» (2026-05/06) → «алматы», «шымкент», «усть-каменогорск»."""
    return re.sub(r"\s+", "", re.sub(r"(?<=\w)\.\.\.(?=\w)", "-", str(s))).lower()


def city_of(s):
    return CITY_MAP.get(squash(s).rstrip("*"))


def clean_value(v):
    """'2444)' → 244 (сноска), '123*' → 123, '103,0' → 103.0, '...'/'-'/'х' → NaN."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("\xa0", "").replace(" ", "").rstrip("*")   # «…*», «123*» — сноска-звёздочка
    if s in EMPTY:
        return np.nan
    s = s.replace(",", ".")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\d\)", s)
    if m:
        s = m.group(1)
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        raise ValueError(f"не число: {v!r}")
    return float(s)


def russian_part(text):
    """Русская часть двуязычной ячейки: «Нан / Хлеб» → «Хлеб»; «қазақша⏎по-русски» → «по-русски»."""
    t = str(text).strip()
    if "/" in t and not re.search(r"\d/\d", t):
        return re.sub(r"\s+", " ", t.split("/")[-1]).strip(" :")
    lines = [l.strip() for l in re.split(r"\n|\s{2,}", t) if l.strip()]  # языки — через перенос или пробелы
    kaz = [i for i, l in enumerate(lines) if KAZ.search(l)]
    if kaz:
        tail = lines[kaz[-1] + 1:]
        if not tail:  # «жоғары сұрыпты высшего сорта» в одной строке: русское — после последнего казахского слова
            words = lines[kaz[-1]].split()
            last = max(i for i, w in enumerate(words) if KAZ.search(w))
            tail = [" ".join(words[last + 1:])] if words[last + 1:] else []
        lines = tail
    elif len(lines) >= 2:
        lines = lines[len(lines) // 2:]
    return re.sub(r"\s+", " ", " ".join(lines)).strip(" :")


def check_month(text, month, where):
    """Внутри файла должен быть тот же месяц, что и в имени."""
    y, m = int(month[:4]), int(month[5:])
    if not re.search(MONTH_GEN[m], str(text).lower()):
        raise ValueError(f"{where}: в заголовке «{str(text)[:90]}» нет месяца {month}")
    if re.search(r"\b(19|20)\d{2}\b", str(text)) and str(y) not in str(text):
        raise ValueError(f"{where}: в заголовке «{str(text)[:90]}» другой год, ожидали {y}")


# ---------------------------------------------------------------- чтение файлов
def workbook(path, tmp):
    """Путь к книге с ценами: для RAR — распаковка во временную папку и выбор bulprod*/Б-18-09-М."""
    if path.suffix.lower() != ".rar":
        return path
    env = {**os.environ, "LC_ALL": "en_US.UTF-8"}
    names = subprocess.run([BSDTAR, "-tf", str(path)], capture_output=True, text=True, env=env, check=True).stdout.split("\n")
    if any(n.startswith("/") or ".." in Path(n).parts for n in names if n):
        raise ValueError("небезопасные пути в архиве")
    dest = Path(tmp) / path.stem
    dest.mkdir()
    r = subprocess.run([BSDTAR, "-xf", str(path), "-C", str(dest)], env=env, capture_output=True, text=True)
    if r.returncode:
        first = (r.stderr.strip().splitlines() or [""])[0][-90:]
        raise ValueError(f"{BSDTAR} не распаковал архив ({first}). Нужен bsdtar с libarchive ≥ 3.6: "
                         "задайте путь в переменной BSDTAR (см. README, «Зависимости»)")
    cands = [p for p in dest.rglob("*.xls*") if re.search(r"bulprod|Б-18-09", p.name)]
    if len(cands) != 1:
        raise ValueError(f"в архиве ожидали одну книгу с ценами, нашли {[p.name for p in cands]}")
    return cands[0]


def parse_transposed(sheets, month, where):
    """Макет T → [(город_сырой, группа_рус, товар_рус, цена)]. Текущий месяц — столбец перед «индекс»."""
    out, group = [], ""
    data = [(n, df) for n, df in sheets.items() if re.fullmatch(r"List\d+|1\.\d+", n)]
    month_checked = False
    for name, df in data:
        idx_row = next((i for i in range(min(10, len(df)))
                        if any("индекс" in str(v).lower() for v in df.iloc[i])), None)
        if idx_row is None:
            continue
        item_row, group_row = idx_row - 1, idx_row - 2
        idx_cols = [j for j in range(df.shape[1]) if "индекс" in str(df.iat[idx_row, j]).lower()]
        if not month_checked:
            check_month(df.iat[idx_row, idx_cols[0] - 1], month, f"{where} [{name}]")
            month_checked = True
        city_rows = [(i, city_of(df.iat[i, 0])) for i in range(idx_row + 1, len(df)) if city_of(df.iat[i, 0])]
        if not city_rows:
            raise ValueError(f"{where} [{name}]: не нашёл строк с городами")
        unknown = [str(df.iat[i, 0]) for i in range(idx_row + 1, len(df))
                   if isinstance(df.iat[i, 0], str) and df.iat[i, 0].strip() and not city_of(df.iat[i, 0])
                   and not re.search(r"соның|Жалғасы|^\*|Ескерту|Примечание|ішінде", df.iat[i, 0])]
        if unknown:
            raise ValueError(f"{where} [{name}]: неизвестные города {unknown}")
        txt = lambda r, c: df.iat[r, c].strip() if r >= 0 and isinstance(df.iat[r, c], str) and df.iat[r, c].strip() else ""
        for j in idx_cols:
            start = j - 2
            g, it = txt(group_row, start), txt(item_row, start)
            if re.fullmatch(r"(Жалғасы\s*/?\s*)?Продолжение|Жалғасы", g):  # заголовок «Продолжение» — не группа
                g = ""
            if g and it:          # начало новой группы: «Нан / Хлеб» над «…высшего сорта»
                group, item = russian_part(g), it
            elif g:                 # товар без группы: название в строке групп («Печенье сахарное»)
                group, item = "", g
            elif it:                # продолжение текущей группы (в т. ч. с прошлого листа)
                item = it
            else:
                raise ValueError(f"{where} [{name}]: пустое название товара в столбце {start}")
            ru = russian_part(item)
            if not ru:  # казахское и русское название в соседних ячейках: «жоғары сұрыпты» | «высшего сорта»
                row = item_row if txt(item_row, start) else group_row
                ru = next((russian_part(txt(row, c)) for c in (start + 1, start + 2) if txt(row, c)), "")
            if not ru:
                raise ValueError(f"{where} [{name}]: нет русского названия у «{item}»")
            for i, city in city_rows:
                out.append((city, group, ru, df.iat[i, j - 1]))
    if not out:
        raise ValueError(f"{where}: не нашёл листов с ценами")
    return out


def parse_wide(df, month, where):
    """Макет W → [(город, '', товар_рус, цена)] и строка единиц."""
    hdr = next((i for i in range(min(8, len(df))) if sum(city_of(v) is not None for v in df.iloc[i]) >= 10), None)
    if hdr is None:
        raise ValueError(f"{where}: не нашёл шапку с городами")
    cols = {j: city_of(df.iat[hdr, j]) for j in range(df.shape[1]) if city_of(df.iat[hdr, j])}
    title = " ".join(str(v) for v in df.iloc[:hdr, :].values.ravel() if isinstance(v, str))
    check_month(re.sub(r".*(Розничные цены[^|]*)", r"\1", title), month, where)
    last = df.shape[1] - 1
    ru_last = last not in cols and df.iloc[hdr + 1:, last].astype(str).str.contains("[А-Яа-я]").sum() > 10
    unit_txt = next((v for v in df.iloc[:hdr + 1].values.ravel() if isinstance(v, str) and "в тенге за" in v), "")
    out = []
    for i in range(hdr + 1, len(df)):
        item = df.iat[i, last] if ru_last else df.iat[i, 0]
        if not isinstance(item, str) or not item.strip():
            continue
        vals = [df.iat[i, j] for j in cols]
        if all(not isinstance(v, (int, float, str)) or (isinstance(v, float) and np.isnan(v)) for v in vals):
            continue
        if re.search(r"Шығыс|Исх|Жауапты|Ответствен|департамент", item, re.I):
            break
        for j, city in cols.items():
            out.append((city, "", re.sub(r"\s+", " ", item).strip(), df.iat[i, j]))
    return out, unit_txt


def parse_file(path, tmp):
    m = re.search(r"(\d{4}-\d{2})(_\w+)?\.", path.name)
    month, variant = m.group(1), (m.group(2) or "").lstrip("_")
    sheets = pd.read_excel(workbook(path, tmp), sheet_name=None, header=None, dtype=object, engine="calamine")
    if "1" in sheets:
        rows, unit_txt = parse_wide(sheets["1"], month, path.name)
        layout = "W"
    else:
        rows, unit_txt, layout = parse_transposed(sheets, month, path.name), "в тенге за килограмм", "T"
    return month, variant, layout, unit_txt, rows


# ---------------------------------------------------------------- единый список товаров
# Ключ — название после norm_key(): русская часть, «группа | товар» если товар записан со строчной
# (макет T: «Хлеб | пшеничный из муки высшего сорта»), без единиц. Значение — (единое название, единица, тип):
#   same      — тот же товар, отличается только оформление (регистр, группа, «...» вместо «-»);
#   renamed   — другое название того же товара, цена на стыке без скачка;
#   redefined — БНС поменял определение товара (жирность, часть туши, категория): ряд склеен,
#               но на стыке возможен скачок — см. retail_item_map.csv, столбец jump_pct.
# Товары без пары остаются под своим названием (ряд короче).
KG, L, DOZ = "кг", "литр", "десяток"
ITEM_MAP = {
    "Хлеб | пшеничный из муки высшего сорта": ("Хлеб пшеничный из муки высшего сорта", KG, "same"),
    "Хлеб пшеничный из муки высшего сорта": ("Хлеб пшеничный из муки высшего сорта", KG, "same"),
    "Хлеб | пшеничный из муки первого сорта": ("Хлеб пшеничный из муки первого сорта", KG, "same"),
    "Хлеб пшеничный из муки первого сорта": ("Хлеб пшеничный из муки первого сорта", KG, "same"),
    "Хлеб | ржано-пшеничный": ("Хлеб ржано-пшеничный", KG, "same"),
    "Хлеб ржано-пшеничный": ("Хлеб ржано-пшеничный", KG, "same"),
    "Мука пшеничная | высшего сорта": ("Мука пшеничная высшего сорта", KG, "same"),
    "Мука пшеничная высшего сорта": ("Мука пшеничная высшего сорта", KG, "same"),
    "Мука пшеничная | первого сорта": ("Мука пшеничная первого сорта", KG, "same"),
    "Мука пшеничная первого сорта": ("Мука пшеничная первого сорта", KG, "same"),
    "Макаронные изделия | вермишель": ("Вермишель", KG, "same"), "Вермишель": ("Вермишель", KG, "same"),
    "Макаронные изделия | лапша": ("Лапша", KG, "same"), "Лапша": ("Лапша", KG, "same"),
    "Макаронные изделия | рожки": ("Рожки", KG, "same"), "Рожки": ("Рожки", KG, "same"),
    "Печенье сахарное": ("Печенье сахарное", KG, "same"), "Пряники": ("Пряники", KG, "same"),
    "Соль": ("Соль, кроме экстра", KG, "renamed"), "Соль, кроме экстра": ("Соль, кроме экстра", KG, "same"),
    "Дрожжи": ("Дрожжи", KG, "same"), "Горох": ("Горох", KG, "same"),
    "Яйца": ("Яйца 1 категория", DOZ, "redefined"), "Яйца 1 категория": ("Яйца 1 категория", DOZ, "same"),
    "Рис шлифованный, полированный": ("Рис шлифованный, полированный", KG, "same"),
    "Крупы | манная": ("Крупа манная", KG, "same"), "Крупа манная": ("Крупа манная", KG, "same"),
    "Крупы | пшено": ("Пшено", KG, "same"), "Пшено": ("Пшено", KG, "same"),
    "Крупы | гречневая": ("Крупа гречневая", KG, "same"), "Крупа гречневая": ("Крупа гречневая", KG, "same"),
    "Крупы | овсяная": ("Крупа овсяная", KG, "same"), "Крупа овсяная": ("Крупа овсяная", KG, "same"),
    "Крупы | перловая": ("Крупа перловая", KG, "same"), "Крупа перловая": ("Крупа перловая", KG, "same"),
    "Чечевица": ("Чечевица", KG, "same"),
    "Молочные продукты | молоко сырое": ("Молоко сырое", L, "same"),
    "Молочные продукты | молоко пастеризованное": ("Молоко пастеризованное (без указания жирности)", L, "same"),
    "Молочные продукты | молоко пастеризованное 2,5%": ("Молоко пастеризованное 2,5%", L, "same"),
    "Молоко пастеризованное 2,5%": ("Молоко пастеризованное 2,5%", L, "same"),
    "Молоко 2,2-2,5% жирности": ("Молоко пастеризованное 2,5%", L, "redefined"),
    "Молочные продукты | молоко пастеризованное 3,2%": ("Молоко пастеризованное 3,2-4%", L, "redefined"),
    "Молоко пастеризованное 3,2-4%": ("Молоко пастеризованное 3,2-4%", L, "same"),
    "Молоко 3,2-4,5% жирности": ("Молоко пастеризованное 3,2-4%", L, "redefined"),
    "Молочные продукты | сметана": ("Сметана", KG, "same"), "Сметана": ("Сметана", KG, "same"),
    "Молочные продукты | кефир": ("Кефир (без указания жирности)", L, "same"),
    "Молочные продукты | кефир 2,5%": ("Кефир 2,5%", L, "same"), "Кефир 2,5%": ("Кефир 2,5%", L, "same"),
    "Кефир 2-3% жирности": ("Кефир 2,5%", L, "redefined"),
    "Молочные продукты | кефир 3,2%": ("Кефир 3,2%", L, "same"),
    "Молочные продукты | творог": ("Творог 5-9% жирности", KG, "redefined"),
    "Творог 5-9% жирности": ("Творог 5-9% жирности", KG, "same"),
    "Молочные продукты | сыр сычужный": ("Сыр твердый", KG, "redefined"), "Сыр твердый": ("Сыр твердый", KG, "same"),
    "Сыр твердый, полутвердый": ("Сыр твердый", KG, "redefined"),
    "Масло сливочное, несолёное": ("Масло сливочное, несолёное", KG, "same"),
    "Масло сливочное": ("Масло сливочное, несолёное", KG, "redefined"),
    "Масло растительно-сливочное (спрэд)": ("Масло растительно-сливочное (спрэд)", KG, "same"),
    "Масло подсолнечное": ("Масло подсолнечное", L, "same"),
    "Маргарин": ("Маргарин", KG, "same"), "Майонез": ("Майонез", KG, "same"),
    "Мясо | говядина": ("Говядина с костями", KG, "redefined"),
    "Мясо | говядина лопаточно-грудная часть": ("Говядина с костями", KG, "redefined"),
    "Говядина с костями": ("Говядина с костями", KG, "same"),
    "Мясо | баранина": ("Баранина с костями", KG, "renamed"),
    "Мясо | баранина с костями": ("Баранина с костями", KG, "same"), "Баранина с костями": ("Баранина с костями", KG, "same"),
    "Баранина, включая бескостную": ("Баранина с костями", KG, "redefined"),
    "Мясо | свинина": ("Свинина с костями", KG, "redefined"),
    "Мясо | свинина лопаточная часть": ("Свинина с костями", KG, "redefined"),
    "Свинина с костями": ("Свинина с костями", KG, "same"),
    "Свинина, включая бескостную": ("Свинина с костями", KG, "redefined"),
    "Мясо | конина": ("Конина с костями", KG, "renamed"),
    "Мясо | конина с костями": ("Конина с костями", KG, "same"), "Конина с костями": ("Конина с костями", KG, "same"),
    "Конина, включая бескостную": ("Конина с костями", KG, "redefined"),
    "Мясо | куры": ("Куры", KG, "same"), "Куры": ("Куры", KG, "same"),
    "Мясные продукты | колбаса варёная": ("Колбаса варёная", KG, "same"), "Колбаса варёная": ("Колбаса варёная", KG, "same"),
    "Мясные продукты | колбаса полукопчёная": ("Колбаса полукопчёная", KG, "same"),
    "Колбаса полукопчёная": ("Колбаса полукопчёная", KG, "same"),
    "Мясные продукты | сало (шпик)": ("Сало (шпик)", KG, "same"),
    "Мясные продукты | печень говяжья": ("Печень говяжья", KG, "same"), "Печень говяжья": ("Печень говяжья", KG, "same"),
    "Мясные продукты | окорочка куриные": ("Окорочка куриные", KG, "same"), "Окорочка куриные": ("Окорочка куриные", KG, "same"),
    "Тушенка из говядины": ("Тушенка из говядины", "банка 350 г", "same"),
    "Рыба | свежая или охлажденная": ("Рыба свежая или охлажденная", KG, "same"),
    "Рыба | мороженная, обезглавленная": ("Рыба мороженая, обезглавленная", KG, "same"),
    "Рыба | соленая и копченая (без деликатесной)": ("Рыба соленая и копченая (без деликатесной)", KG, "same"),
    "Рыба соленая и копченая (без деликатесной)": ("Рыба соленая и копченая (без деликатесной)", KG, "same"),
    "Рыба соленая и копченая (без деликатесной): скумбрия холодного копчения": ("Скумбрия холодного копчения", KG, "same"),
    "Скумбрия холодного копчения": ("Скумбрия холодного копчения", KG, "same"),
    "Скумбрия копченая": ("Скумбрия холодного копчения", KG, "redefined"),
    "Сельдь": ("Сельдь соленая", KG, "renamed"), "Сельдь соленая": ("Сельдь соленая", KG, "same"),
    "Консервы рыбные неделикатесные": ("Консервы рыбные неделикатесные", "условная банка", "same"),
    "Консервы рыбные неделикатесные: шпроты в масле": ("Шпроты в масле", "банка 240 г", "same"),
    "Шпроты в масле": ("Шпроты в масле", "банка 240 г", "same"),
    "Карамель фруктово-ягодная": ("Карамель", KG, "redefined"), "Карамель": ("Карамель", KG, "same"),
    "Конфеты неглазированные шоколадом": ("Конфеты неглазированные шоколадом", KG, "same"),
    "Конфеты глазированные шоколадом": ("Конфеты глазированные шоколадом", KG, "same"),
    "Сахар-песок": ("Сахар-песок", KG, "same"),
    "Чай чёрный, байховый": ("Чай чёрный, байховый", KG, "same"), "Чай чёрный": ("Чай чёрный, байховый", KG, "renamed"),
    "Питьевая вода, продаваемая в емкостях": ("Питьевая вода в емкостях", L, "same"),
    "Водка": ("Водка", L, "same"),
    "Картофель и овощи | картофель": ("Картофель", KG, "same"), "Картофель": ("Картофель", KG, "same"),
    "Картофель и овощи | капуста белокочанная": ("Капуста белокочанная", KG, "same"),
    "Капуста белокочанная": ("Капуста белокочанная", KG, "same"),
    "Картофель и овощи | лук репчатый": ("Лук репчатый", KG, "same"), "Лук репчатый": ("Лук репчатый", KG, "same"),
    "Картофель и овощи | чеснок": ("Чеснок", KG, "same"),
    "Картофель и овощи | свекла": ("Свекла", KG, "same"), "Свекла": ("Свекла", KG, "same"),
    "Овощи и фрукты | морковь": ("Морковь", KG, "same"), "Морковь": ("Морковь", KG, "same"),
    "Овощи и фрукты | огурцы свежие": ("Огурцы", KG, "renamed"), "Огурцы": ("Огурцы", KG, "same"),
    "Овощи и фрукты | помидоры свежие": ("Помидоры", KG, "renamed"), "Помидоры": ("Помидоры", KG, "same"),
    "Овощи и фрукты | яблоки": ("Яблоки", KG, "same"), "Яблоки": ("Яблоки", KG, "same"),
    "Овощи и фрукты | курага": ("Курага", KG, "same"), "Курага": ("Курага", KG, "same"),
    "Овощи и фрукты | бананы": ("Бананы", KG, "same"), "Бананы": ("Бананы", KG, "same"),
    "Овощи и фрукты | апельсины": ("Апельсины", KG, "same"), "Апельсины": ("Апельсины", KG, "same"),
    "Овощи и фрукты | лимоны": ("Лимоны", KG, "same"), "Лимоны": ("Лимоны", KG, "same"),
    "Овощи и фрукты | фасоль": ("Фасоль", KG, "same"),
    "Овощи и фрукты | кукуруза консервированная": ("Кукуруза консервированная", KG, "same"),
}
UNIT_IN_NAME = [(r",?\s*литр$", L), (r",?\s*десяток$", DOZ), (r",?\s*(\d+)\s*(?:г|гр|грамм)$", "банка {0} г"),
                (r",?\s*усл\.\s*банка$", "условная банка")]


def norm_key(group, item):
    """(группа, товар) из файла → (ключ ITEM_MAP, единица из названия или None)."""
    t = re.sub(r"(?<=\w)\.\.\.(?=\w)", "-", item)        # 2026-05: «Сахар...песок», «2...3%»
    t = re.sub(r"^литр\s+", "", t).strip()               # «литр Питьевая вода…» (единица попала в начало)
    t = re.sub(r"\s+", " ", t).replace(" ,", ",")
    unit = None
    for pat, u in UNIT_IN_NAME:
        m = re.search(pat, t)
        if m:
            unit, t = u.format(*m.groups()), t[:m.start()].strip()
            break
    if group and t[:1].islower():
        t = f"{group} | {t}"
    return t, unit


def unit_of_header(txt):
    t = str(txt).lower()
    if "килограм" in t or not t:
        return KG
    raise ValueError(f"неизвестная единица в шапке: {txt!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="*", type=Path)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--show-map", action="store_true", help="напечатать таблицу соответствия названий")
    ap.add_argument("--dump-raw", type=Path, help="сохранить сырые записи (для отладки)")
    a = ap.parse_args()
    files = a.files or sorted(RAW.glob("bns_retail_food_*"))
    if not files:
        sys.exit(f"Нет файлов в {RAW} — сначала python src/download_retail.py")
    recs, unknown = [], set()
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            try:
                month, variant, layout, unit_txt, rows = parse_file(f, tmp)
                hdr_unit = unit_of_header(unit_txt)
                for city, group, item, v in rows:
                    key, name_unit = norm_key(group, item)
                    if key not in ITEM_MAP:
                        unknown.add(key)
                        continue
                    canon, unit, how = ITEM_MAP[key]
                    if name_unit and name_unit != unit:
                        raise ValueError(f"«{item}»: единица в названии «{name_unit}», в таблице соответствия «{unit}»")
                    # нет единицы в названии («Молоко 2,2-2,5%», «Тушенка» в 2026-01…06) — берём из ITEM_MAP
                    try:
                        price = clean_value(v)
                    except ValueError as e:
                        raise ValueError(f"{city}, «{item}»: {e}") from None
                    recs.append((month, variant, layout, city, item, key, canon, unit, how, price))
            except (ValueError, subprocess.CalledProcessError) as e:
                sys.exit(f"ОШИБКА {f.name}: {e}")
    if unknown:
        sys.exit("Нет в ITEM_MAP (добавьте):\n  " + "\n  ".join(sorted(unknown)))
    df = pd.DataFrame(recs, columns=["month", "variant", "layout", "city", "item_raw", "key", "item", "unit", "how", "price_kzt"])
    if a.dump_raw:
        df.to_pickle(a.dump_raw)

    # --- (а) декабрь 2022 из двух наименований совпадает по Алматы
    if {"food", "goods_services"} <= set(df.variant):
        j = df[df.month == "2022-12"].pivot_table(index=["city", "item"], columns="variant", values="price_kzt", aggfunc="first")
        alm = j.loc["Алматы"]
        diff = alm[~((alm["food"] == alm["goods_services"]) | (alm["food"].isna() & alm["goods_services"].isna()))]
        if len(diff):
            sys.exit(f"ПРОВЕРКА (а): декабрь 2022, Алматы — источники расходятся:\n{diff}")
        other = j[~((j["food"] == j["goods_services"]) | (j["food"].isna() & j["goods_services"].isna()))]
        print(f"(а) декабрь 2022, Алматы: {len(alm)} товаров совпадают в обоих источниках"
              f" (все города: расхождений {len(other)} из {len(j)})")
    out = df[df.variant != "goods_services"]           # декабрь 2022 в итоговом ряду — из «продовольственных»

    # --- (в) нет месяцев-дублей и дублей (месяц, город, товар)
    if out.groupby("month").variant.nunique().max() > 1 or out.duplicated(["month", "city", "item"]).any():
        dup = out[out.duplicated(["month", "city", "item"], keep=False)].head(10)
        sys.exit(f"ПРОВЕРКА (в): дубли (месяц, город, товар):\n{dup}")
    # --- (б) овощи в Алматы 40–600 тг/кг
    veg = out[(out.city == "Алматы") & out.item.isin(VEG)]
    bad = veg[~veg.price_kzt.between(*VEG_RANGE)]
    if len(bad):
        sys.exit(f"ПРОВЕРКА (б): цены овощей в Алматы вне {VEG_RANGE}:\n{bad[['month', 'item', 'price_kzt']]}")
    missing_veg = sorted(set(out.month) - set(veg.dropna(subset=['price_kzt']).groupby('month').item.nunique().loc[lambda s: s == 4].index))
    if missing_veg:
        sys.exit(f"ПРОВЕРКА (б): нет цены овощей в Алматы за {missing_veg}")
    print(f"(б) картофель, капуста, лук, морковь в Алматы: {len(veg)} значений, все в {VEG_RANGE[0]}–{VEG_RANGE[1]} тг/кг")
    print(f"(в) месяцев {out.month.nunique()}, дублей нет")

    out = mark_breaks(out)
    res = out[["month", "city", "item", "price_kzt", "unit", "break_before"]].sort_values(["month", "city", "item"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    res.to_csv(a.out, index=False)
    print(f"OK: {a.out} — {res.month.nunique()} месяцев ({res.month.min()} … {res.month.max()}), "
          f"{res.city.nunique() - 1} городов + РК, {res.item.nunique()} товаров, {len(res)} строк, "
          f"пустых цен {res.price_kzt.isna().sum()}")
    nb = res[res.break_before].drop_duplicates(["month", "item"]).groupby("month").item.apply(list)
    for mo, items in nb.items():
        print(f"break_before = True: {mo} — {len(items)} товаров"
              + ("" if mo == METHOD_BREAK else f": {', '.join(sorted(items))}"))

    # --- таблица соответствия: период каждого исходного названия и скачок цены по РК на стыке
    rk = out[out.city == RK]
    m = (out.groupby(["item", "key", "how", "unit"]).agg(first=("month", "min"), last=("month", "max"),
         months=("month", "nunique"), layout=("layout", lambda s: "".join(sorted(set(s))))).reset_index())
    jumps = []
    for r in m.itertuples():
        prev = rk[(rk.item == r.item) & (rk.month < r.first)]
        cur = rk[(rk.key == r.key) & (rk.month == r.first)].price_kzt
        if len(prev) and len(cur) and prev.month.max() == _prev_month(r.first):
            p0 = prev[prev.month == prev.month.max()].price_kzt.iloc[0]
            jumps.append(round((cur.iloc[0] / p0 - 1) * 100, 1) if p0 == p0 and cur.iloc[0] == cur.iloc[0] else None)
        else:
            jumps.append(None)
    m["jump_pct"] = jumps          # изменение цены по РК в первый месяц этого названия к прошлому месяцу ряда
    m = m.sort_values(["item", "first"])
    m.rename(columns={"key": "source_name", "how": "match"}).to_csv(a.out.with_name("retail_item_map.csv"), index=False)
    if a.show_map:
        print("\nСоответствие названий (единое ← исходное; тип; период; скачок цены по РК на стыке):")
        for r in m.itertuples():
            j = "" if r.jump_pct is None or r.jump_pct != r.jump_pct else f"  стык {r.jump_pct:+.1f}%"
            print(f"  {r.item} [{r.unit}] ← «{r.key}»  ({r.how}; {r.first}…{r.last}){j}")


METHOD_BREAK = "2021-01"   # смена методики и макета (п. 2.8 data_audit): разрыв у всех товаров
BASKET_BREAK = "2026-01"   # новая корзина: разрыв у товаров, сменивших название (renamed / redefined)


def mark_breaks(out):
    """break_before = True в первом месяце после смены методики: рост через этот стык не считать.
    2021-01 — у всех товаров, у которых есть история до стыка; 2026-01 — у товаров, у которых в этом
    месяце исходное название сменилось и тип соответствия renamed или redefined."""
    out = out.copy()
    out["break_before"] = False
    before = set(out.loc[out.month < METHOD_BREAK, "item"])
    out.loc[(out.month == METHOD_BREAK) & out.item.isin(before), "break_before"] = True
    k_prev = out[out.month == _prev_month(BASKET_BREAK)].groupby("item").key.agg(set)
    k_now = out[out.month == BASKET_BREAK].groupby("item").agg(key=("key", lambda s: set(s)), how=("how", lambda s: set(s)))
    changed = [i for i, r in k_now.iterrows()
               if i in k_prev.index and r.key != k_prev[i] and r.how & {"renamed", "redefined"}]
    out.loc[(out.month == BASKET_BREAK) & out.item.isin(changed), "break_before"] = True
    return out


def _prev_month(mo):
    y, m = int(mo[:4]), int(mo[5:])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


if __name__ == "__main__":
    main()
