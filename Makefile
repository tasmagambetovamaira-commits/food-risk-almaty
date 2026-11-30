# Одна команда от сырых данных до сайта: make update
PY ?= .venv/bin/python

update:
	$(PY) src/prepare.py
	$(PY) src/explore.py
	$(PY) src/stationarity.py
	$(PY) src/backtest.py
	$(PY) src/backtest_models.py
	$(PY) src/items.py
	$(PY) src/diagnostics.py
	$(PY) src/ifpa.py
	$(PY) src/decision_value.py
	$(PY) src/nowcast.py
	$(PY) src/prices_tenge.py
	$(PY) src/calculator.py
	$(PY) src/scenarios.py
	$(PY) src/harvest_signal.py
	$(PY) src/cities.py
	$(PY) src/export_artifact.py
	@echo "Готово. Локальный просмотр: make serve -> http://localhost:8000/site/"

# Быстрое обновление без бэктеста (если не менялись данные прошлых лет)
artifact:
	$(PY) src/export_artifact.py

serve:
	$(PY) -m http.server 8000

# Reality Check ноября 2026 (протокол prereg/reality_check_protocol.md, D25): скачивает факт; если ноября ещё нет —
# «Ноябрь ещё не опубликован», ничего не меняется; если есть — свежие курсы НБРК (src/download_nbk.py), разбор,
# черновик постмортема и make update
reality-check:
	$(PY) src/reality_check_run.py

# Генеральная репетиция на октябре 2026 (без сети; сайт, prereg и постмортем не трогает)
reality-check-dry:
	$(PY) src/reality_check_run.py --dry-run-month 2026-10

.PHONY: update artifact serve reality-check reality-check-dry
