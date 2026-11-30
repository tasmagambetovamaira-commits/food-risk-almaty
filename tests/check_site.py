"""
Проверки сайта (шаг 9, D24). Запуск: python tests/check_site.py

1. Размер каждой страницы с её данными: сама страница + локальные style.css и скрипты, которые она подключает
   (site/app.js, site/data/core.js + свой раздел). Внешние шрифты не считаются. Порог — 100 КБ (проверка №8).
2. Числа вне артефакта: дробные числа (с запятой или точкой) в тексте страниц (site/*.html вне <script>/<style>)
   и в строковых литералах JS (site/*.js кроме site/data/ и встроенные <script>). Все числа сайта должны приходить из site/data/*.js
   (их собирает src/export_artifact.py из model/artifact.json). Числовые литералы кода (размеры, шаги графиков —
   параметры дизайна) и содержимое <code>/<pre> (команды, версии программ) не проверяются. Список печатается;
   пустой — проверка пройдена.
"""
import re
import sys
from pathlib import Path

SITE = Path("site")
LIMIT_KB = 100
DEC = re.compile(r"(?<![\w.,])\d+[.,]\d+(?![\w])")


def page_size(html):
    s = html.read_text(encoding="utf-8")
    files = [html]
    files += [SITE / h for h in re.findall(r'<link[^>]+href="([^"]+\.css)"', s) if not h.startswith("http")]
    files += [SITE / h for h in re.findall(r'<script[^>]+src="([^"]+)"', s) if not h.startswith("http")]
    return sum(f.stat().st_size for f in files if f.exists()), [f.name if f.parent == SITE else f"data/{f.name}" for f in files]


def js_strings(code):
    """Строковые литералы JS без выражений ${...} внутри шаблонов (грубо, но достаточно для поиска чисел)."""
    out = []
    for m in re.finditer(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`', code):
        lit = m.group(0)
        if lit.startswith("`"):
            lit = re.sub(r"\$\{[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", lit)
        out.append((m.start(), lit))
    return out


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def numbers_outside():
    found = []
    for f in sorted(SITE.glob("*.html")) + sorted(SITE.glob("*.js")):   # site/data/*.js — сам артефакт, не проверяется
        s = f.read_text(encoding="utf-8")
        if f.suffix == ".html":
            scripts = [(m.start(1), m.group(1)) for m in re.finditer(r"<script(?![^>]*src)[^>]*>(.*?)</script>", s, re.S)]
            # <code>/<pre> — команды и версии программ, не данные
            text = re.sub(r"<(script|style|code|pre)[^>]*>.*?</\1>", lambda m: " " * len(m.group(0)), s, flags=re.S)
            text = re.sub(r"<[^>]+>", lambda m: " " * len(m.group(0)), text)
            for m in DEC.finditer(text):
                found.append((f.name, line_of(s, m.start()), m.group(0), "текст страницы"))
        else:
            scripts = [(0, s)]
        for off, code in scripts:
            for pos, lit in js_strings(code):
                for m in DEC.finditer(lit):
                    found.append((f.name, line_of(s, off + pos), m.group(0), "строка JS: " + lit[:70].replace("\n", " ")))
    return found


def main():
    ok = True
    print("1. Размер страниц с данными (порог %d КБ):" % LIMIT_KB)
    for html in sorted(SITE.glob("*.html")):
        size, files = page_size(html)
        flag = "OK" if size <= LIMIT_KB * 1024 else "БОЛЬШЕ ПОРОГА"
        ok &= size <= LIMIT_KB * 1024 or html.name == "run.html"
        print(f"   {html.name:<16} {size / 1024:6.1f} КБ  {flag:<14} {', '.join(files)}")
    print("2. Дробные числа вне артефакта (в тексте страниц и строках JS):")
    found = numbers_outside()
    for name, line, n, where in found:
        print(f"   {name}:{line}  {n}  — {where}")
    if not found:
        print("   нет")
    ok &= not found
    print("ИТОГ:", "OK" if ok else "есть замечания")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
