"""
Итоговые входные данные калькулятора закупки (единственные файлы, которые он читает).

  data/processed/per_capita_for_calc.csv — crop, kg_per_year, year, region, source, method, status, comment:
      по одной строке на овощ, единая база «потребление г. Алматы» (DECISIONS D08–D10). Картофель — прямое
      значение обследования домохозяйств (D5) по Алматы. Лук (МСХ, выпуск 29.10.2026), капуста и морковь (наш
      упрощённый баланс) — значения по РК × коэффициент Алматы/РК по «овощам всего» из того же обследования
      (status = assumption).
  data/processed/calc_inputs.csv — parameter, value, unit, date, source, comment: население г. Алматы
      (последняя дата БНС), минимальная доля и минимальная скидка (Приказ МСХ № 280), ставки потерь.

Запуск: python src/build_calc_inputs.py  (после prepare_balance.py, prepare_consumption.py, prepare_population.py)

AI-assisted: see AI_USE entry A23; reviewed and tested by Майра, Айтуар.
"""

import sys
from pathlib import Path

import pandas as pd

P = Path("data/processed")
YEAR = 2025
D5_ITEM = {"potato": "potato"}            # в обследовании домохозяйств отдельно есть только картофель (и «овощи всего»)
ALMATY = "г. Алматы"
RK = "Республика Казахстан"


def sp(x):
    return f"{x:,.0f}".replace(",", " ")


def main():
    need = ["veg_balance_annual.csv", "consumption_per_capita.csv", "population.csv", "veg_loss_rates.csv"]
    miss = [n for n in need if not (P / n).exists()]
    if miss:
        sys.exit(f"нет {miss} — сначала prepare_balance.py, prepare_consumption.py, prepare_population.py")
    bal = pd.read_csv(P / "veg_balance_annual.csv")
    cons = pd.read_csv(P / "consumption_per_capita.csv")
    pop = pd.read_csv(P / "population.csv")
    rates = pd.read_csv(P / "veg_loss_rates.csv")

    veg = cons[(cons.item == "vegetables_total") & (cons.period == YEAR)].set_index("region").kg_per_capita_year
    k = veg[ALMATY] / veg[RK]
    k_txt = (f"коэффициент Алматы/РК = {veg[ALMATY]:.1f} / {veg[RK]:.1f} = {k:.3f} "
             f"(«овощи всего», обследование домохозяйств БНС, {YEAR})")
    rows = []
    for crop in ("potato", "onion", "cabbage", "carrot"):
        d5 = cons[(cons.item == D5_ITEM.get(crop)) & (cons.region == ALMATY) & (cons.period == YEAR)]
        if len(d5):
            rk = cons[(cons.item == D5_ITEM[crop]) & (cons.region == RK) & (cons.period == YEAR)].kg_per_capita_year.iloc[0]
            v = d5.kg_per_capita_year.iloc[0]
            rows.append((crop, round(v, 1), YEAR, ALMATY, "bns_household_survey", "обследование домашних хозяйств (D5)",
                         "final", f"БНС, КСП 645101, г. Алматы {v:.1f} кг/чел в год (РК {rk:.1f}); подтверждает баланс БНС "
                         f"«личное потребление / население» ≈ 45 кг по РК; значение БНС «на душу» 103 кг не используется"))
        elif crop == "onion":
            o = bal[(bal.source == "moa_secondary") & (bal.published == "2026-10-29") & (bal.crop == "onion")
                    & (bal.item == "consumption_per_capita_kg") & (bal.year == YEAR)]
            v = o.value_t.iloc[0]
            rows.append(("onion", round(v * k, 1), YEAR, ALMATY, "moa_secondary × bns_household_survey",
                         "РК × коэффициент Алматы по овощам (обследование ДХ 2025)", "assumption",
                         f"РК {v:.1f} кг — выпуск МСХ 29.10.2026 (перепечатка gurk.kz, потери уже вычтены); {k_txt}; "
                         "в обследовании лук отдельно не выделен"))
        else:
            r = bal[(bal.source == "own_calc") & (bal.crop == crop) & (bal.item == "consumption_per_capita_kg") & (bal.year == YEAR)]
            v = r.value_t.iloc[0]
            rows.append((crop, round(v * k, 1), YEAR, ALMATY, "own_calc × bns_household_survey",
                         "РК × коэффициент Алматы по овощам (обследование ДХ 2025)", "assumption",
                         f"РК {v:.1f} кг — наш упрощённый баланс ((производство D3 + импорт − экспорт − потери) / население); "
                         f"{k_txt}; " + r.comment.iloc[0]))
    pc = pd.DataFrame(rows, columns=["crop", "kg_per_year", "year", "region", "source", "method", "status", "comment"])
    pc.to_csv(P / "per_capita_for_calc.csv", index=False)

    alm = pop[pop.region == ALMATY].sort_values("date").iloc[-1]
    inp = [("population_almaty", int(alm.population), "человек", alm.date, "БНС, численность населения (по месяцам), id 6589",
            f"на начало месяца; {alm.comment}"),
           ("share_min", 0.30, "доля трёхмесячной потребности", "2025-12-31", "Приказ МСХ РК № 280, п. 13-10",
            "«не менее 30 процентов от трехмесячной потребности населения» — капуста, картофель, лук, морковь; "
            "норма действует с 31.12.2025 (приказ № 464); docs/sources/prikaz_280_notes.md"),
           ("share_forward_max", 0.50, "доля трёхмесячной потребности", "", "Приказ МСХ РК № 280, п. 13-3",
            "объём СЗПТ по форвардным договорам — «до 50 процентов от трехмесячной потребности населения»"),
           ("discount_min", 0.10, "доля ниже рыночной розничной цены", "", "Приказ МСХ РК № 280, п. 18",
            "«удержания цен на 10 или более процентов ниже официальных рыночных значений розничных цен» — через предельную торговую надбавку"),
           ("budget_share_forward", 0.70, "доля бюджетных средств фонда", "", "Приказ МСХ РК № 280, п. 16-1",
            "70% бюджетных средств — на форвардные договоры"),
           ("forward_prepayment_max", 0.70, "доля суммы форвардного договора", "", "Приказ МСХ РК № 280, п. 13-2",
            "предоплата не более 70%, окончательный расчёт после поставки"),
           ("forward_deadline_winter_spring", "01-02", "день-месяц", "", "Приказ МСХ РК № 280, п. 13-4",
            "до 1 февраля ТЕКУЩЕГО финансового года — на зимне-весенний период СЛЕДУЮЩЕГО года (на весну 2027 — до 01.02.2026)"),
           ("intervention_decision_workdays", 2, "рабочих дней", "", "Приказ МСХ РК № 280, п. 25",
            "решение о товарных интервенциях — не позднее 2 рабочих дней при росте цен")]
    for r in rates.itertuples():
        inp.append((f"loss_rate_{r.crop}", r.loss_rate, "доля производства", "", "veg_loss_rates.csv: " + r.source,
                    f"{r.status}; {r.comment}"))
    ci = pd.DataFrame(inp, columns=["parameter", "value", "unit", "date", "source", "comment"])
    ci.to_csv(P / "calc_inputs.csv", index=False)
    print(f"OK: {P / 'per_capita_for_calc.csv'} ({k_txt})")
    print(pc[["crop", "kg_per_year", "year", "region", "status", "method"]].to_string(index=False))
    print(f"OK: {P / 'calc_inputs.csv'}"); print(ci[["parameter", "value", "unit", "date", "source"]].to_string(index=False))


if __name__ == "__main__":
    main()
