"""
Скачивает показатель «Талдау» одной командой через внутренний API (src/taldau_api.py), без браузера.

Готовые наборы (--preset):
  cpi_food        ИПЦ «Продовольственные товары», месяц, «отчетный период к предыдущему периоду»
                  (ID показателя 703076; разрезы: регионы 67, соотнесение периодов 848, товары 2753)
                  → data/raw/taldau_cpi_food_{регион}_monthly_{дата}.json для --regions
  harvest_701275  валовой сбор отдельных с/х культур (701275), год, все категории хозяйств, все земли;
                  картофель, капуста, капуста кочанная, лук, лук репчатый, морковь и турнепс, морковь столовая,
                  овощи; РК и все области → data/raw/harvest/taldau_harvest_701275_{дата}.json

Произвольный показатель:
  python src/download_taldau.py --index 703076 --period 4 --measure 7 \\
      --terms 741880,2695730,4772574 --dics 67,848,2753 --name cpi_food_all --out data/raw
Коды разрезов смотреть через taldau_api.children(...) или на странице показателя (перехват запросов).

Файл — ответ API как есть: {"request": …, "downloaded": …, "periods": GetIndexPeriods, "rows": [...]};
для --regions сохраняются только корень (РК) и выбранные регионы — значения не меняются.
Существующие файлы не перезаписываются. Пауза между запросами ≥ 3 с (taldau_api.PAUSE).

AI-assisted: see AI_USE entry A23; reviewed and tested by Майра, Айтуар.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import taldau_api as t

RK = 741880
CPI = dict(index=703076, period=4, measure=7, dics=[67, 848, 2753])
CPI_PREV_PERIOD = 2695730          # «отчетный период к предыдущему периоду» (НЕ 2695731 «к декабрю прошлого года»)
CPI_FOOD = 4772574                 # «Продовольственные товары»
HARVEST = dict(index=701275, period=7, measure=11, dics=[67, 109, 488, 3136])   # measure 11 — килограмм
HARVEST_TERMS = [808497, 450122]   # виды земель «Всего», категории «Все категории хозяйств»
CROPS = {18930240: "Картофель", 18930156: "Капуста", 18930157: "Капуста кочанная", 18930216: "Лук",
         18930217: "Лук репчатый", 18930211: "Морковь и турнепс", 18930212: "Морковь столовая",
         18932634: "Овощи"}
CITY = {"almaty": "Г.АЛМАТЫ", "astana": "Г.АСТАНА", "shymkent": "Г.ШЫМКЕНТ"}


def save(path, payload):
    if path.exists():
        print(f"  = {path} уже есть — не перезаписываю")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"  + {path} ({path.stat().st_size // 1024} КБ, строк {len(payload.get('rows', []))})")


def one(index, period, measure, terms, dics, keep_rows=None):
    pr = t.periods(index, period, measure, terms, dics)
    rows = t.fetch(index, period, measure, terms, dics)
    if keep_rows:
        rows = [r for r in rows if r["row"] in keep_rows]
    return {"request": dict(index=index, period=period, measure=measure, terms=terms, dics=dics),
            "downloaded": date.today().isoformat(), "periods": pr, "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", choices=["cpi_food", "harvest_701275"])
    ap.add_argument("--regions", default="astana,shymkent", help="для cpi_food: almaty,astana,shymkent")
    ap.add_argument("--index", type=int); ap.add_argument("--period", type=int); ap.add_argument("--measure", type=int)
    ap.add_argument("--terms"); ap.add_argument("--dics"); ap.add_argument("--name"); ap.add_argument("--out", default="data/raw")
    a = ap.parse_args()
    today = date.today().isoformat()

    if a.preset == "cpi_food":
        terms = [RK, CPI_PREV_PERIOD, CPI_FOOD]
        for reg in a.regions.split(","):
            payload = one(CPI["index"], CPI["period"], CPI["measure"], terms, CPI["dics"],
                          keep_rows={"РЕСПУБЛИКА КАЗАХСТАН", CITY[reg]})
            payload["request"].update(comparison="отчетный период к предыдущему периоду", goods="Продовольственные товары",
                                      region=CITY[reg])
            save(Path("data/raw") / f"taldau_cpi_food_{reg}_monthly_{today}.json", payload)
    elif a.preset == "harvest_701275":
        out = {"request": dict(HARVEST, terms_fixed=HARVEST_TERMS, crops=CROPS), "downloaded": today, "crops": []}
        path = Path("data/raw/harvest") / f"taldau_harvest_701275_{today}.json"
        if path.exists():
            print(f"  = {path} уже есть — не перезаписываю"); return
        for cid, name in CROPS.items():
            terms = [RK, *HARVEST_TERMS, cid]
            p = one(HARVEST["index"], HARVEST["period"], HARVEST["measure"], terms, HARVEST["dics"])
            p["crop_id"], p["crop"] = cid, name
            out["crops"].append(p)
            print(f"  {name}: строк {len(p['rows'])}, периоды {p['periods']['periodNameList'][0]} … {p['periods']['periodNameList'][-1]}")
        out["rows"] = [r for c in out["crops"] for r in c["rows"]]
        save(path, out)
    else:
        if not all([a.index, a.period, a.measure, a.terms, a.dics, a.name]):
            sys.exit("нужны --preset или --index --period --measure --terms --dics --name")
        payload = one(a.index, a.period, a.measure, [int(x) for x in a.terms.split(",")], [int(x) for x in a.dics.split(",")])
        save(Path(a.out) / f"taldau_{a.name}_{today}.json", payload)


if __name__ == "__main__":
    main()
