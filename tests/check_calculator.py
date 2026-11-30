"""
Проверка приёмки (шаг 7): формула калькулятора в браузере (calcVeg, site/calculator-page.js) даёт те же числа, что
src/calculator.py при параметрах по умолчанию (outputs/calculator_results.csv, scenario = default) и в условном
сценарии хранения, включая точки безубыточности S* и S*_10 и k из 12. Запуск: make serve (в другом окне), затем python tests/check_calculator.py
"""
import sys

import pandas as pd
from playwright.sync_api import sync_playwright

URL = "http://localhost:8000/site/calculator.html"
COLS = ["volume_t", "sold_t", "purchase_mln", "s_star", "s_star10", "saving_median_mln", "saving_p10_mln",
        "saving_p90_mln", "k_loss"]

res = pd.read_csv("outputs/calculator_results.csv")
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    pg.goto(URL)
    pg.wait_for_function("window.calcVeg && (window.ARTIFACT || true)")
    js = pg.evaluate("""async () => { const A = await loadArtifact(); const out = {};
        for (const [sc, extra] of [["default", {}], ["storage_example_conditional", {storage_kzt_kg_month: 10}]])
          out[sc] = A.calculator.veg.map(v => ({item: v.item, ...calcVeg(v, {...defaultCalcParams(A.calculator), ...extra})}));
        return out; }""")
    b.close()

worst = 0.0
for sc, rows in js.items():
    for r in rows:
        py = res[(res.scenario == sc) & (res["item"] == r["item"])].iloc[0]
        for c in COLS:
            tol = 0 if c == "k_loss" else 0.01               # k — целое; остальное — округление CSV (4 знака)
            d = abs(r[c] - py[c])
            worst = max(worst, d)
            if d > tol:
                sys.exit(f"НЕ СОВПАДАЕТ: {sc} {r['item']} {c}: app.js {r[c]:.4f} против calculator.py {py[c]:.4f}")
print(f"OK: calculator-page.js calcVeg = src/calculator.py (4 овоща × 2 сценария × {len(COLS)} величин; макс. расхождение {worst:.2e})")
