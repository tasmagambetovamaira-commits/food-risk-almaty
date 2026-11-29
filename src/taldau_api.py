"""
Клиент внутреннего API «Талдау» (taldau.stat.gov.kz) — тех же запросов, что делает страница показателя
(найдены перехватом сетевых запросов Playwright, 29.11.2026). Без браузера, только requests.

  periods_list(index)                          — периодичности показателя: [{'id': 7, 'name': 'Год'}, …]
  segments(index, period)                      — разрезы (справочники): dicIds и их названия
  children(index, period, terms, order, node)  — значения разреза: регионы, товары, «соотнесение периодов»…
  periods(index, period, measure, terms, dics) — список дат показателя: dateList ('122020'), periodNameList
  tree(index, period, measure, terms, dics, parent) — данные: строки разреза parent (регион и его дети),
                                                     ключи 'y<dateId>' — значения в базовой единице measure
  fetch(...)                                   — удобная обёртка: строки × периоды → длинная таблица

Между запросами — пауза PAUSE (≥ 3 с): госсайты блокируют частые обращения. Упавший запрос не повторяется
сразу — пауза ×3 и одна повторная попытка.

AI-assisted: see AI_USE entry A23; reviewed and tested by Майра, Айтуар.
"""

import time

import requests

BASE = "https://taldau.stat.gov.kz/ru/"
PAUSE = 3.5
_s = requests.Session()
_s.headers.update({"User-Agent": "Mozilla/5.0 (research script)", "X-Requested-With": "XMLHttpRequest"})
_last = [0.0]


def _post(path, data, timeout=300):
    for attempt in (1, 2):
        wait = PAUSE * (1 if attempt == 1 else 3) - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _s.post(BASE + path, data=data, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise


def periods_list(index):
    return _post("NewIndex/GetPeriodList", {"node": 1, "indexId": index, "keyword": "", "id": 1})


def segments(index, period):
    return _post("NewIndex/GetSegmentList", {"node": index, "indexId": index, "periodId": period, "keyword": "", "id": index})


def children(index, period, terms, order, node=-1, dic_count=None, idx=1):
    """Значения разреза номер order (1…) под узлом node; terms — уже выбранные значения предыдущих разрезов."""
    data = [("node", node), ("termId", ""), ("dicCount", dic_count or len(terms) + 1), ("orderNum", order),
            ("idx", idx), ("periodId", period), ("indexId", index), ("keyword", ""), ("id", node)]
    data += [("terms", t) for t in terms]
    return _post("NewIndex/getTermBranchEx", data)


def periods(index, period, measure, terms, dics):
    return _post("NewIndex/GetIndexPeriods", {
        "p_index_id": index, "p_period_id": period, "p_measure_id": measure, "p_parent_id": "",
        "p_term_id": terms[0], "p_terms": ",".join(map(str, terms)), "p_dicIds": ",".join(map(str, dics))})


def tree(index, period, measure, terms, dics, parent=""):
    """Строки первого разреза: parent='' — корень (например, РК), parent=<id> — его дети (области)."""
    return _post("NewIndex/GetIndexTreeData", {
        "p_parent_id": parent, "p_index_id": index, "p_keyword": "", "p_period_id": period, "p_measure_id": measure,
        "p_term_id": terms[0], "p_terms": ",".join(map(str, terms)), "p_dicIds": ",".join(map(str, dics)),
        "idx": 0, "filter": '[{"property":null,"value":null}]', "id": parent})


def fetch(index, period, measure, terms, dics, with_children=True):
    """Длинная таблица [{'row_id', 'row', 'date_id', 'value'}] — корень и (опционально) его дети."""
    rows = tree(index, period, measure, terms, dics)
    if with_children and rows:
        rows = rows + tree(index, period, measure, terms, dics, parent=rows[0]["id"])
    out = []
    for r in rows:
        for k, v in r.items():
            if k.startswith("y") and k[1:].isdigit():
                out.append({"row_id": r["id"], "row": r["text"].strip(), "date_id": k[1:], "value": v})
    return out
