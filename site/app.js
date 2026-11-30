/* Общий код сайта: загрузка данных, шапка и подвал, форматирование, графики.
   Сайт ничего не оценивает: все числа — из site/data/*.js, которые собирает src/export_artifact.py из того же
   model/artifact.json (D24). Каждая страница подключает site/data/core.js и файл своего раздела. */

const C = { carrot: "#F26B1D", steppe: "#5AAEE8", grey: "#3A4856", ink: "#E9EDF1", line: "#243241", grid: "#18232F", axis: "#4A5A6A", band: "#132536", bandText: "#8CC8F0" };
const NS = "http://www.w3.org/2000/svg";
const MONTHS = ["январь","февраль","март","апрель","май","июнь","июль","август","сентябрь","октябрь","ноябрь","декабрь"];
const MON3 = ["янв","фев","мар","апр","май","июн","июл","авг","сен","окт","ноя","дек"];
/* Названия моделей по-русски (технические имена — только на странице «Методы», в скобках) */
const MODEL_RU = { ar1_seasonal: "сезонная авторегрессия", sarima: "SARIMA", ets_seasonal: "экспоненциальное сглаживание",
  combo_mean: "среднее моделей", seasonal_naive: "как в прошлом году", climatology: "сезонная норма",
  seasonal_mean3: "среднее за 3 прошлых года", ar1_drivers: "сезонная авторегрессия + курс и мировые цены",
  B0: "мост: недельные цены + прошлый месяц", B1: "мост: только недельные цены", B2: "мост: недельные цены + сезон", bridge_veg: "мост по недельным ценам" };
const RULE_RU = { R0: "как в прошлом году", R1: "точечный прогноз", R2: "осторожная оценка (q75)", always: "всегда закупать", never: "никогда не закупать" };
function ruleList(s) { return s.split(", ").map(r => RULE_RU[r] || r).join(" / "); }

function num(x, d = 1) { return (x < 0 ? "−" : "") + Math.abs(x).toFixed(d).replace(".", ","); }
function pct(x, d = 1) { return num(x, d) + "%"; }
function pp(x, d = 1) { return (x > 0 ? "+" : "") + num(x, d) + " п.п."; }
function $(id) { return document.getElementById(id); }
function put(id, text) { const e = $(id); if (e) e.textContent = text; }
function putAll(cls, text) { document.querySelectorAll("." + cls).forEach(e => e.textContent = text); }

function loadArtifact() {
  if (!window.DATA || !window.DATA.meta) return Promise.reject(new Error("нет site/data/core.js"));
  fillShell(window.DATA);
  return Promise.resolve(window.DATA);
}
function dmy(iso) { const [y, m, d] = iso.split("-"); return d ? `${d}.${m}.${y}` : `${m}.${y}`; }
function monthName(iso) { const [y, m] = iso.split("-"); return MONTHS[+m - 1] + " " + y; }
/* Шапка и подвал одинаковые на всех страницах; даты — из core */
function fillShell(A) {
  // прокручиваемые таблицы и код доступны с клавиатуры (WCAG: scrollable-region-focusable)
  document.querySelectorAll(".table-wrap, pre").forEach(e => {
    e.tabIndex = 0; e.setAttribute("role", "region");
    if (!e.getAttribute("aria-label")) e.setAttribute("aria-label", e.tagName === "PRE" ? "Команды, прокручиваются" : "Таблица, прокручивается по горизонтали");
  });
  putAll("v-thru", monthName(A.meta.data_through));
  putAll("v-frozen", dmy(A.meta.frozen));
  putAll("v-built", dmy(A.meta.built));
}
function showLoadError() {
  const m = document.querySelector("main");
  if (m) m.insertAdjacentHTML("afterbegin",
    '<p class="loading-error wrap">Данные не загрузились. Откройте сайт по ссылке из README или запустите <code>make serve</code> в папке проекта.</p>');
}

function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  parent.appendChild(e); return e;
}
/* Очистить график, сохранив <title> — его читают экранные дикторы (aria-labelledby) */
function clearSvg(svg) { [...svg.childNodes].forEach(n => { if (n.nodeName.toLowerCase() !== "title") svg.removeChild(n); }); }
function widthOf(svg) { const p = svg.parentNode; return Math.max(280, Math.round((p && p.clientWidth) || svg.getBoundingClientRect().width) || 700); }
function niceStep(range) { return range > 8 ? 2 : range > 3 ? 1 : 0.5; }

/* Вертикальные столбцы. opts: colors, ref (линия порога), refLabel, band [i0,i1] (подсветка окна), height */
function columns(svg, labels, values, opts = {}) {
  clearSvg(svg);
  const W = widthOf(svg), H = opts.height || (W < 520 ? 210 : 250);
  const L = 32, R = 6, T = 16, B = 28;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const lo = Math.min(0, ...values), hi = Math.max(...values, opts.ref || 0) * 1.1;
  const y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const bw = (W - L - R) / values.length;
  if (opts.band) {
    const [a, b] = opts.band;
    el("rect", { x: L + a * bw, y: T - 10, width: (b - a + 1) * bw, height: H - T - B + 10, fill: C.band, rx: 6 }, svg);
    el("text", { x: L + a * bw + 6, y: T + 2, style: "font-size:12px;font-weight:600;fill:" + C.bandText }, svg, opts.bandLabel || "");
  }
  const step = niceStep(hi - lo);
  for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) {
    el("line", { x1: L, x2: W - R, y1: y(t), y2: y(t), stroke: C.grid }, svg);
    el("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end", style: "font-size:11px" }, svg, num(t, step < 1 ? 1 : 0));
  }
  values.forEach((v, i) => {
    el("rect", { x: L + i * bw + bw * 0.16, y: Math.min(y(v), y(0)), width: bw * 0.68,
                 height: Math.max(1, Math.abs(y(v) - y(0))), fill: opts.colors ? opts.colors[i] : C.steppe }, svg);
    const every = bw < 22 ? 2 : 1;
    if (i % every === 0) el("text", { x: L + i * bw + bw / 2, y: H - B + 16, "text-anchor": "middle", style: "font-size:11px" }, svg, labels[i]);
  });
  el("line", { x1: L, x2: W - R, y1: y(0), y2: y(0), stroke: C.axis }, svg);
  if (opts.ref) {
    el("line", { x1: L, x2: W - R, y1: y(opts.ref), y2: y(opts.ref), stroke: C.carrot, "stroke-dasharray": "6 4", "stroke-width": 1.6 }, svg);
    el("text", { x: W - R, y: y(opts.ref) - 6, "text-anchor": "end", style: "font-size:12px;font-weight:600;fill:" + C.carrot }, svg, opts.refLabel || "");
  }
}

/* Горизонтальные столбцы с подписью значения */
function rows(svg, labels, values, colors) {
  clearSvg(svg);
  const W = widthOf(svg), rh = 26, L = W < 520 ? 112 : 150, R = 44, T = 4;
  const H = T + rh * values.length + 4;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const lo = Math.min(0, ...values), hi = Math.max(...values);
  const x = v => L + (v - lo) / (hi - lo) * (W - L - R);
  values.forEach((v, i) => {
    const yy = T + i * rh;
    el("text", { x: L - 8, y: yy + 17, "text-anchor": "end", style: "font-size:13px;fill:" + C.ink }, svg, labels[i]);
    el("rect", { x: Math.min(x(v), x(0)), y: yy + 5, width: Math.max(1.5, Math.abs(x(v) - x(0))), height: rh - 10, fill: colors[i] }, svg);
    el("text", { x: Math.max(x(v), x(0)) + 6, y: yy + 17, style: "font-size:12px" }, svg, num(v));
  });
}

function redraw(fn) { let t; addEventListener("resize", () => { clearTimeout(t); t = setTimeout(fn, 150); }); }

/* ---------- Скролл-история главной: один график сезонов, 5 шагов ----------
   1 — каждая весна дорожает; 2 — порог; 3 — прогноз 2027 и интервал «8 из 10»; 4 — осторожная оценка (q75) против
   порога — решение; 5 — 2022: чего модель не видит (прогноз сезона из января против факта). */
function Stage(svg, A) {
  const S = A.seasons, D = A.decision, miss = A.headline.miss_2022;
  const items = S.map(s => ({ key: s.year, label: "’" + String(s.year).slice(2), v: s.growth, exact: s.growth_exact }))
    .concat([{ key: 2027, label: "’27", v: 0 }]);
  const W = () => widthOf(svg);
  const hi = Math.max(...S.map(s => s.growth), D.janapr_hi80) * 1.08;
  let nodes = null, ref, refT, ann, whisk, q75m, missM, H, L = 30, R = 8, T = 22, B = 28;
  function build() {
    clearSvg(svg);
    const w = W(); H = w < 520 ? 210 : 380;
    svg.setAttribute("viewBox", `0 0 ${w} ${H}`);
    const y = v => T + (hi - v) / hi * (H - T - B);
    for (let t = 0; t <= hi; t += 2) {
      el("line", { x1: L, x2: w - R, y1: y(t), y2: y(t), stroke: C.grid }, svg);
      el("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end", style: "font-size:11px" }, svg, num(t, 0));
    }
    const bw = (w - L - R) / items.length;
    nodes = items.map((it, i) => {
      const r = el("rect", { x: L + i * bw + bw * .16, width: bw * .68, rx: 2 }, svg);
      r.style.y = y(0) + "px"; r.style.height = "0px"; r.style.fill = C.steppe;
      if (bw >= 22 || i % 2 === 0 || it.key === 2027)
        el("text", { x: L + i * bw + bw / 2, y: H - B + 16, "text-anchor": "middle", style: "font-size:11px" + (it.key === 2027 ? ";fill:#fff;font-weight:600" : "") }, svg, it.label);
      return { r, it, y, cx: L + i * bw + bw / 2, bw };
    });
    el("line", { x1: L, x2: w - R, y1: y(0), y2: y(0), stroke: C.axis }, svg);
    ref = el("line", { x1: L, x2: w - R, y1: y(D.threshold), y2: y(D.threshold), stroke: C.carrot, "stroke-dasharray": "6 5", "stroke-width": 1.6, opacity: 0 }, svg);
    refT = el("text", { x: L + 6, y: y(D.threshold) - 7, "text-anchor": "start", opacity: 0, style: "font-size:12px;font-weight:600;fill:" + C.carrot }, svg, "порог " + pct(D.threshold, 2));
    const n27 = nodes[nodes.length - 1];
    whisk = el("g", { opacity: 0 }, svg);
    el("line", { x1: n27.cx, x2: n27.cx, y1: y(D.janapr_hi80), y2: y(D.janapr_lo80), stroke: "#fff", "stroke-width": 1.5 }, whisk);
    [D.janapr_lo80, D.janapr_hi80].forEach(v => el("line", { x1: n27.cx - n27.bw * .3, x2: n27.cx + n27.bw * .3, y1: y(v), y2: y(v), stroke: "#fff", "stroke-width": 1.5 }, whisk));
    q75m = el("g", { opacity: 0 }, svg);
    el("line", { x1: n27.cx - n27.bw * .45, x2: n27.cx + n27.bw * .45, y1: y(D.janapr_q75), y2: y(D.janapr_q75), stroke: C.carrot, "stroke-width": 3 }, q75m);
    const n22 = nodes.find(n => n.it.key === 2022);
    missM = el("g", { opacity: 0 }, svg);
    if (n22 && miss) {
      el("line", { x1: n22.cx - n22.bw * .5, x2: n22.cx + n22.bw * .5, y1: y(miss.forecast), y2: y(miss.forecast), stroke: "#fff", "stroke-width": 2.5, "stroke-dasharray": "3 2" }, missM);
      el("text", { x: n22.cx + n22.bw * .7, y: y(miss.forecast) + 4, "text-anchor": "start", style: "font-size:12px;font-weight:700;fill:#fff" }, missM, "ждали " + pct(miss.forecast, 1));
    }
    ann = el("text", { x: 0, y: 0, opacity: 0, "text-anchor": "end", style: "font-size:12px;font-weight:700;fill:#fff" }, svg, "");
  }
  function set(step) {
    if (!nodes) build();
    const y = nodes[0].y;
    nodes.forEach(({ r, it }) => {
      let v = it.v, fill = C.steppe, op = 1;
      if (it.key === 2027) { v = step >= 3 ? D.janapr_forecast : 0; fill = "#fff"; }
      else if (step >= 2 && it.exact > D.threshold_exact) fill = C.carrot;   // точные значения: 2019 = порогу
      if (step >= 3 && step <= 4 && it.key !== 2027) op = .3;
      if (step === 5 && it.key !== 2022) op = .25;
      r.style.y = Math.min(y(v), y(0)) + "px";
      r.style.height = Math.abs(y(v) - y(0)) + "px";
      r.style.fill = fill; r.style.opacity = op;
    });
    const showRef = step >= 2;
    ref.setAttribute("opacity", showRef ? 1 : 0); refT.setAttribute("opacity", showRef ? 1 : 0);
    whisk.setAttribute("opacity", step === 3 ? 1 : 0);
    q75m.setAttribute("opacity", step === 4 ? 1 : 0);
    missM.setAttribute("opacity", step === 5 ? 1 : 0);
    const n27 = nodes[nodes.length - 1], n22 = nodes.find(n => n.it.key === 2022);
    const lab = step === 3 ? [n27, D.janapr_forecast, pct(D.janapr_forecast, 2)]
      : step === 4 ? [n27, D.janapr_q75, pct(D.janapr_q75, 2) + " — осторожная оценка"]
      : step === 5 && n22 ? [n22, n22.it.v, "факт " + pct(n22.it.v, 1)] : null;
    if (lab) {
      ann.setAttribute("x", lab[0].cx - lab[0].bw * .6); ann.setAttribute("y", y(lab[1]) - 6);
      ann.textContent = lab[2]; ann.setAttribute("opacity", 1);
    } else ann.setAttribute("opacity", 0);
  }
  return { set, rebuild: () => { nodes = null; } };
}

/* Число, которое «досчитывается» один раз при загрузке */
function countUp(elm, to, d = 2, ms = 1400) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { elm.textContent = num(to, d); return; }
  const t0 = performance.now();
  (function tick(t) {
    const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    elm.textContent = num(to * e, d);
    if (k < 1) requestAnimationFrame(tick);
  })(t0);
}

