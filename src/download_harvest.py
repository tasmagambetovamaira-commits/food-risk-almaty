"""
D3. Скачивает валовой сбор сельскохозяйственных культур БНС (stat.gov.kz, раздел «Статистика
сельского, лесного, охотничьего и рыбного хозяйства»).

  А  динамическая таблица «Валовый сбор основных сельскохозяйственных культур» — картофель и овощи
     открытого и закрытого грунта по всем регионам, 2004–2025, тыс. тонн (основной ряд);
  Б  «Уточненная посевная площадь, урожайность и валовый сбор основных с/х культур» — по РК за 1990–2025,
     тыс. тонн (только для сверки по РК);
  В  том 2 «Валовый сбор сельскохозяйственных культур в РК за ГГГГ год», лист 7 — морковь, лук, капуста,
     картофель по регионам, центнеры; найдены тома за 2022, 2024, 2025.

Результат: data/raw/harvest/bns_harvest_{что}_{годы}.(xls|xlsx). Существующие файлы не перезаписываются.
Ручная выгрузка Талдау (показатель 701275) кладётся в ту же папку отдельно — этот скрипт её не трогает.

Запуск: python src/download_harvest.py [--out DIR]

AI-assisted: see AI_USE entry A21; reviewed and tested by Майра, Айтуар.
"""

import argparse
import time
from pathlib import Path

import requests

OUT = Path("data/raw/harvest")
API = "https://stat.gov.kz/api/iblock/element/{id}/file/ru/"
FILES = [  # (имя без расширения, ссылка, откуда — для README/ledger)
    ("bns_harvest_potato_vegetables_regions_2004-2025", API.format(id=8154),
     "динамическая таблица «Валовый сбор основных сельскохозяйственных культур» (А)"),
    ("bns_harvest_area_yield_rk_1990-2025", API.format(id=466568),
     "«Уточненная посевная площадь, урожайность и валовый сбор основных с/х культур» (Б)"),
    ("bns_harvest_crops_regions_2025", API.format(id=474819), "том 2 «Валовый сбор с/х культур в РК за 2025 год» (В)"),
    ("bns_harvest_crops_regions_2024", API.format(id=301855), "том 2 «Валовый сбор с/х культур в РК за 2024 год» (В)"),
    ("bns_harvest_crops_regions_2022",
     "https://stat.gov.kz/upload/iblock/0b6/5975y6js385zc5br7jtf17q2v12nbntb/2-%D1%82%D0%BE%D0%BC%202022%20%D1%80%D1%83%D1%81.xlsx",
     "том 2 «Валовый сбор с/х культур в РК за 2022 год» (В)"),
]
EXT = {"application/vnd.ms-excel": "xls",
       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx"}
MAGIC = [(b"PK\x03\x04", "xlsx"), (b"\xd0\xcf\x11\xe0", "xls")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0 (research script)"})
    got, have, failed = [], [], []
    for stem, url, what in FILES:
        old = [p for p in a.out.glob(stem + ".*") if p.suffix in (".xls", ".xlsx")]
        if old:
            have.append(old[0].name)
            continue
        try:
            r = s.get(url, timeout=120)
            r.raise_for_status()
            ext = EXT.get(r.headers.get("Content-Type", "").split(";")[0].strip())
            ext = ext or next((e for sig, e in MAGIC if r.content.startswith(sig)), None)
            if ext is None:
                raise ValueError(f"не Excel: {r.headers.get('Content-Type')!r}")
            path = a.out / f"{stem}.{ext}"
            tmp = path.with_name(path.name + ".part")
            tmp.write_bytes(r.content)
            tmp.rename(path)
            got.append(f"{path.name} ({len(r.content) // 1024} КБ) — {what}")
        except Exception as e:  # noqa: BLE001
            failed.append(f"{stem}: {e}")
        time.sleep(0.5)
    print(f"Скачано {len(got)}, уже были {len(have)}, ошибок {len(failed)}")
    for x in got:
        print("  +", x)
    for x in have:
        print("  =", x)
    for x in failed:
        print("  ОШИБКА", x)


if __name__ == "__main__":
    main()
