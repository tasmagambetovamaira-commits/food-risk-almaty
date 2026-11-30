"""
Проверка приёмки №10 (шаг 9): трассировка ключевых чисел 4,88 / 0,82 [0,27; 1,59] / 4,21 / 5,78.
Для каждого числа: все пути цепочки существуют, число пересчитывается из источника и совпадает с промежуточным
файлом, полем артефакта и тем, что выводит сайт. Таблица цепочек — ledger/data_audit.md, раздел 5.
Запуск: python tests/check_trace.py
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "src")
import models                                   # noqa: E402
from benchmarks import cumulative               # noqa: E402

RAW = "data/raw/taldau_cpi_food_monthly_2026-11-22.xls"
PATHS = [RAW, "src/prepare.py", "data/processed/monthly.csv", "src/explore.py", "outputs/eda_summary.csv",
         "outputs/jan_apr_by_year.csv", "src/models.py", "src/reality_check.py", "prereg/reality_check_forecast.csv",
         "prereg/prereg.md", "src/backtest_models.py", "outputs/model_backtest_decision_oct.csv",
         "src/export_artifact.py", "model/artifact.json", "site/data/core.js", "site/index.html",
         "site/forecast.html", "site/forecast-page.js", "site/products-page.js", "site/app.js"]

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(f"   {'OK ' if cond else 'НЕТ'} {name}" + (f" — {detail}" if detail else ""))


print("0. Пути цепочек существуют")
for p in PATHS:
    check(p, Path(p).exists())

A = json.loads(Path("model/artifact.json").read_text(encoding="utf-8"))
core = Path("site/data/core.js").read_text(encoding="utf-8")
C = json.loads(core[core.index("{}, ") + 4:core.rindex(")")])
D, CD = A["decision"], C["decision"]
prereg = Path("prereg/prereg.md").read_text(encoding="utf-8")
site_js = {f: Path(f).read_text(encoding="utf-8") for f in ["site/index.html", "site/forecast-page.js", "site/products-page.js"]}
df = models.add_driver_growth(pd.read_csv("data/processed/monthly.csv", index_col="month", parse_dates=True))
models.TARGET = "food_almaty"
y = df["food_almaty"]

print("1. 4,88 — порог дорогой весны")
ja = {yr: cumulative(y[f"{yr}-01":f"{yr}-04"]) for yr in range(2011, 2027)}
calm = [v for yr, v in ja.items() if yr not in (2015, 2016, 2022)]
p75 = float(np.quantile(calm, 0.75))
eda = pd.read_csv("outputs/eda_summary.csv", index_col=0)["value"]
check("пересчёт из monthly.csv (food_almaty) = eda_summary.csv: janapr_p75_calm", abs(p75 - eda["janapr_p75_calm"]) < 1e-3, f"{p75:.4f} / {eda['janapr_p75_calm']}")
check("округление до 0,01 = decision.threshold = core.js", round(p75, 2) == D["threshold"] == CD["threshold"], f"{round(p75, 2)}")
check("decision.threshold_exact = eda", abs(D["threshold_exact"] - eda["janapr_p75_calm"]) < 1e-3)
check("prereg.md §5 содержит «4,88%»", "**4,88%**" in prereg)
check("сайт выводит decision.threshold", all("D.threshold" in s for s in site_js.values()))

print("2. 0,82 [0,27; 1,59] — замороженный прогноз на ноябрь 2026")
rc = pd.read_csv("prereg/reality_check_forecast.csv").query("region == 'almaty' and model == 'ar1_seasonal'").iloc[0]
fc = models.ar1_seasonal(df, df.index.max(), 6)
check("пересчёт моделью из monthly.csv = reality_check_forecast.csv: nov2026_point", round(fc.iloc[0], 2) == rc.nov2026_point, f"{fc.iloc[0]:.4f} / {rc.nov2026_point}")
pz = next(x for x in A["prereg"] if x["region"] == "almaty" and x["model"] == "ar1_seasonal")
check("artifact prereg[almaty, ar1_seasonal] = файл", (pz["nov2026_point"], pz["nov2026_lo80"], pz["nov2026_hi80"]) == (rc.nov2026_point, rc.nov2026_lo80, rc.nov2026_hi80))
check("headline.frozen_nov в core.js = файл", (C["headline"]["frozen_nov"]["point"], C["headline"]["frozen_nov"]["lo80"], C["headline"]["frozen_nov"]["hi80"]) == (rc.nov2026_point, rc.nov2026_lo80, rc.nov2026_hi80))
check("prereg.md §2 содержит «0,82» и «0,27 – 1,59»", "**0,82**" in prereg and "**0,27 – 1,59**" in prereg)
check("сайт выводит frozen_nov / nov2026_point", "frozen_nov" in site_js["site/index.html"] and "nov2026_point" in site_js["site/forecast-page.js"])

print("3. 4,21 — прогноз роста январь–апрель 2027")
ja_point = cumulative(fc["2027-01":"2027-04"])
check("пересчёт моделью = reality_check_forecast.csv: janapr2027_point", round(ja_point, 2) == rc.janapr2027_point, f"{ja_point:.4f}")
check("= decision.janapr_forecast = core.js", round(ja_point, 2) == D["janapr_forecast"] == CD["janapr_forecast"])
check("prereg.md §5 содержит «4,21%»", "**4,21%**" in prereg)
check("сайт выводит decision.janapr_forecast", all("janapr_forecast" in s for s in site_js.values()))

print("4. 5,78 — осторожная оценка (квантиль 0,75)")
dd = pd.read_csv("outputs/model_backtest_decision_oct.csv").query("model == 'ar1_seasonal'")
q = ja_point + float(np.quantile(dd.actual - dd.forecast, 0.75))
check("точка + 75-й процентиль ошибок сезона (model_backtest_decision_oct.csv) = decision.janapr_q75", round(q, 2) == D["janapr_q75"] == CD["janapr_q75"], f"{q:.4f}")
check("сайт выводит decision.janapr_q75", all("janapr_q75" in s for s in site_js.values()))
check("в prereg/deviations.md D1 есть исправление 5,79 → 5,78", "5,784" in Path("prereg/deviations.md").read_text(encoding="utf-8"))

print("ИТОГ:", "OK — проверка №10 пройдена" if ok else "есть расхождения")
sys.exit(0 if ok else 1)
