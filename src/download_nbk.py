"""
Свежие официальные курсы НБРК (USD/KZT, RUB/KZT) для Reality Check (шаг 10, D25).

Источник: RSS Национального Банка РК https://nationalbank.kz/rss/get_rates.cfm?fdate=ДД.ММ.ГГГГ — один запрос
на дату (проверено 30.11.2026: курс на 20.11.2026 = 448,72 USD и 5,49 RUB, как в ручной выгрузке L24).

Что делает:
  - берёт последний файл ручной выгрузки data/raw/nbk_usd_rub_kzt_daily_*.xlsx (L24) и его последний рабочий день;
  - запрашивает рабочие дни (пн–пт) с этого дня по сегодня включительно. Первый день — перекрытие с ручной выгрузкой,
    это проверка источника. Выходные не запрашиваются: средний курс считается только по рабочим дням (ledger 2.4);
  - пауза между запросами ≥ 3 с; упавший запрос не повторяется — загрузка останавливается на нём;
  - сохраняет ответ как есть в НОВЫЙ файл data/raw/nbk_rates_rss_<сегодня>.json: дата запроса, дата в ответе,
    USD/RUB и quant, а также список неудач. Существующие файлы не перезаписываются; старый .xlsx не меняется.

Запуск: python src/download_nbk.py [--out data/raw] [--to ДД.ММ.ГГГГ]
Чтение вместе с ручной выгрузкой: read_rates_combined() — используется в src/reality_check_run.py.
AI-assisted: see AI_USE entry A33; reviewed and tested by Майра, Айтуар.
"""

import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import pandas as pd
import requests

URL = "https://nationalbank.kz/rss/get_rates.cfm?fdate={d}"
PAUSE = 3.5
RAW = Path("data/raw")
CODES = ("USD", "RUB")


def file_date(p):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
    return m.group(1) if m else ""


def latest(raw, pattern):
    fs = sorted(raw.glob(pattern), key=file_date)
    return fs[-1] if fs else None


def read_xlsx(path):
    df = pd.read_excel(path, engine="calamine")
    df["Date"] = pd.to_datetime(df["Date"], format="%d.%m.%Y")
    return df


def parse(xml_text):
    root = ET.fromstring(xml_text)
    out = {"rss_date": (root.findtext("date") or "").strip()}
    for it in root.iter("item"):
        code = (it.findtext("title") or "").strip()
        if code in CODES:
            out[code] = float(it.findtext("description"))
            out[f"{code}_quant"] = int(it.findtext("quant"))
    missing = [c for c in CODES if c not in out]
    if missing:
        raise ValueError(f"в ответе нет {missing}")
    return out


def download(out_dir=RAW, to=None, raw=RAW):
    today = date.today().isoformat()
    path = Path(out_dir) / f"nbk_rates_rss_{today}.json"
    if path.exists():
        print(f"  = {path} уже есть — не перезаписываю, запросов нет")
        return path
    base = latest(raw, "nbk_usd_rub_kzt_daily_*.xlsx")
    if base is None:
        raise FileNotFoundError("нет ручной выгрузки nbk_usd_rub_kzt_daily_*.xlsx (L24)")
    b = read_xlsx(base)
    start = b[b.Date.dt.day_of_week < 5].Date.max()
    end = pd.Timestamp(to) if to else pd.Timestamp(today)
    days = pd.bdate_range(start, end)
    print(f"  НБРК RSS: рабочих дней {len(days)} ({start:%d.%m.%Y} — {end:%d.%m.%Y}), пауза {PAUSE} с")
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0 (research script)"})
    rows, failed, last = [], [], 0.0
    for d in days:
        wait = PAUSE - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        last = time.time()
        url = URL.format(d=d.strftime("%d.%m.%Y"))
        try:
            r = s.get(url, timeout=60)
            r.raise_for_status()
            rows.append({"date": d.strftime("%d.%m.%Y"), "url": url, **parse(r.text)})
        except (requests.RequestException, ValueError, ET.ParseError) as e:
            failed.append({"date": d.strftime("%d.%m.%Y"), "url": url, "error": str(e)[:200]})
            print(f"  ! {d:%d.%m.%Y}: {str(e)[:120]} — останавливаюсь, повторов нет")
            break
    check = None
    if rows:
        first = rows[0]
        bb = b[b.Date == pd.Timestamp(start)].iloc[0]
        check = {"date": first["date"], "xlsx_USD": float(bb.USD), "rss_USD": first["USD"],
                 "xlsx_RUB": float(bb.RUB), "rss_RUB": first["RUB"],
                 "match": bool(abs(bb.USD - first["USD"]) < 1e-6 and abs(bb.RUB - first["RUB"]) < 1e-6)}
        print(f"  сверка с {base.name} на {first['date']}: USD {check['xlsx_USD']} / {check['rss_USD']}, "
              f"RUB {check['xlsx_RUB']} / {check['rss_RUB']} — {'совпадает' if check['match'] else 'НЕ СОВПАДАЕТ'}")
    payload = {"source": URL, "downloaded": today, "base_file": base.name, "overlap_check": check,
               "requested_days": len(days), "rows": rows, "failed": failed}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"  + {path} (дней {len(rows)}, неудач {len(failed)})")
    return path


def read_rates_combined(raw=RAW):
    """Ручная выгрузка (последний .xlsx) + дни из последнего файла RSS после её последней даты.
    Возвращает (таблица Date/usd/rub, список файлов). RSS-строки с несовпавшей сверкой не используются."""
    base = latest(raw, "nbk_usd_rub_kzt_daily_*.xlsx")
    if base is None:
        return None, []
    b = read_xlsx(base)
    df = pd.DataFrame({"Date": b.Date, "usd": b.USD / b.USD_quant, "rub": b.RUB / b.RUB_quant})
    files = [base.name]
    rss = latest(raw, "nbk_rates_rss_*.json")
    if rss is not None and file_date(rss) >= file_date(base):
        d = json.loads(rss.read_text(encoding="utf-8"))
        if d["rows"] and (d.get("overlap_check") or {}).get("match"):
            r = pd.DataFrame(d["rows"])
            r = pd.DataFrame({"Date": pd.to_datetime(r.date, format="%d.%m.%Y"),
                              "usd": r.USD / r.USD_quant, "rub": r.RUB / r.RUB_quant})
            df = pd.concat([df, r[r.Date > df.Date.max()]], ignore_index=True)
            files.append(rss.name)
    return df.sort_values("Date").reset_index(drop=True), files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(RAW))
    ap.add_argument("--to", help="последний день, ДД.ММ.ГГГГ (по умолчанию сегодня)")
    a = ap.parse_args()
    download(a.out, pd.to_datetime(a.to, format="%d.%m.%Y") if a.to else None)


if __name__ == "__main__":
    sys.exit(main())
