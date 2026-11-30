/* Общий код сайта: загрузка данных, шапка и подвал, форматирование, графики.
   Сайт ничего не оценивает: все числа — из site/data/*.js, которые собирает src/export_artifact.py из того же
   model/artifact.json (D24). Каждая страница подключает site/data/core.js и файл своего раздела. */

const C = { carrot: "#F26B1D", steppe: "#5AAEE8", grey: "#3A4856", ink: "#E9EDF1", line: "#243241", grid: "#18232F", axis: "#4A5A6A", band: "#132536", bandText: "#8CC8F0" };
const NS = "http://www.w3.org/2000/svg";
const MONTHS = ["январь","февраль","март","апрель","май","июнь","июль","август","сентябрь","октябрь","ноябрь","декабрь"];
const MON3 = ["янв","фев","мар","апр","май","июн","июл","авг","сен","окт","ноя","дек"];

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
function widthOf(svg) { const p = svg.parentNode; return Math.max(280, Math.round((p && p.clientWidth) || svg.getBoundingClientRect().width) || 700); }
function niceStep(range) { return range > 8 ? 2 : range > 3 ? 1 : 0.5; }

/* Вертикальные столбцы. opts: colors, ref (линия порога), refLabel, band [i0,i1] (подсветка окна), height */
function columns(svg, labels, values, opts = {}) {
  svg.innerHTML = "";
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
  svg.innerHTML = "";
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

/* Сценарий: та же формула, что ar1_seasonal в src/models.py.
   nov — рост в ноябре; shock — добавка к каждому месяцу январь–апрель. Возвращает накопленный рост янв–апр, %. */
function simulate(A, nov, shock) {
  const M = A.model; let y = nov, cum = 1;
  for (const m of [12, 1, 2, 3, 4]) {
    y = M.m[m - 1] + M.phi * y + (m <= 4 ? shock : 0);
    if (m <= 4) cum *= 1 + y / 100;
  }
  return (cum - 1) * 100;
}
/* Какой шок в месяц переводит центральный прогноз за порог (бисекция) */
function shockToThreshold(A) {
  const nov = A.forecast[0].point, thr = A.decision.threshold;
  let a = -3, b = 5;
  for (let k = 0; k < 50; k++) { const c = (a + b) / 2; if (simulate(A, nov, c) > thr) b = c; else a = c; }
  return (a + b) / 2;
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
    svg.innerHTML = "";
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

/* ---------- Калькулятор закупки (шаг 7). Та же формула, что src/calculator.py (проверка: tests/check_calculator.py) */
function quantile(arr, q) {                       // как numpy.quantile (линейная интерполяция)
  const s = [...arr].sort((a, b) => a - b), pos = (s.length - 1) * q, lo = Math.floor(pos), hi = Math.ceil(pos);
  return s[lo] + (s[hi] - s[lo]) * (pos - lo);
}
function calcVeg(v, p) {
  const loss = p.loss[v.item];
  const volT = v.population * v.kg_per_year / 12 * 3 * p.share * p.coef / 1000;
  const buy = v.price_now * (1 - p.discount);
  const spring = v.errors_pct.map(e => v.price_now * (1 + (v.growth_to_april_pct + e) / 100));
  const save = spring.map(sp => volT * 1000 * ((1 - loss) * sp - buy - p.storage_kzt_kg_month * p.storage_months) / 1e6);
  return { volume_t: volT, sold_t: volT * (1 - loss), loss: loss, purchase_mln: volT * 1000 * buy / 1e6,
           s_star: ((1 - loss) * quantile(spring, 0.5) - buy) / p.storage_months,
           s_star10: ((1 - loss) * quantile(spring, 0.1) - buy) / p.storage_months,
           saving_median_mln: quantile(save, 0.5), saving_p10_mln: quantile(save, 0.1), saving_p90_mln: quantile(save, 0.9),
           k_loss: save.filter(x => x < 0).length, n_errors: save.length };
}
function defaultCalcParams(C) {
  const p = { ...C.defaults, loss: {} };
  C.veg.forEach(v => { p.loss[v.item] = v.loss_default; });
  return p;
}
function initCalculator(A) {
  const C = A.calculator, box = $("calcBox");
  if (!C || !box) return;
  const p = defaultCalcParams(C);
  const pc = x => Math.round(x * 100) + "%";
  const sl = (id, label, min, max, step, val, fmt, note) =>
    `<label class="calc-row"><span>${label}: <b id="${id}V">${fmt(val)}</b></span>` +
    `<input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${val}"><small class="muted">${note}</small></label>`;
  box.innerHTML =
    `<div id="calcHead"></div>` +
    `<p class="muted">${C.vs_step5}</p>` +
    sl("cStor", "Хранение, ₸ за кг в месяц", 0, 30, 1, p.storage_kzt_kg_month, x => x + " ₸", "не установлено — по умолчанию 0; любое другое значение — условный сценарий") +
    sl("cShare", "Доля трёхмесячной потребности", 0.1, 0.5, 0.05, p.share, pc, C.sources.share) +
    sl("cDisc", "Скидка при закупке", 0, 0.3, 0.01, p.discount, pc, C.sources.discount) +
    C.veg.map(v => sl("cLoss_" + v.item, `Потери при хранении — ${v.item_ru.toLowerCase()} (${v.loss_status})`, 0, C.defaults.loss_slider_max, 0.01,
      v.loss_default, pc, `по умолчанию ${pc(v.loss_default)}: ${v.loss_source}. Предел ползунка ${pc(C.defaults.loss_slider_max)} — не источник. От потерь зависит S*.`)).join("") +
    `<div class="table-wrap"><table id="calcT"><thead><tr><th>Овощ</th><th>Объём, т</th><th>Закупка, млн ₸</th><th>Потери</th>` +
    `<th>Экономия, млн ₸ (медиана)</th><th>В 8 случаях из 10</th><th>Убыток — в скольких прошлых сезонах</th></tr></thead><tbody></tbody></table></div>` +
    `<p class="muted">${C.note} Хранение ${p.storage_months} мес. (октябрь → конец апреля) — допущение. ` +
    `Коэффициент к объёму — ${num(p.coef, 2)} (${C.sources.coef}).</p>`;
  const render = () => {
    const rs = C.veg.map(v => [v, calcVeg(v, p)]);
    $("calcHead").innerHTML = rs.map(([v, r]) => `<p class="calc-head"><b>${v.item_ru}:</b> ` +
      (r.s_star < 0 ? "в обычный сезон закупка не окупается даже при бесплатном хранении."
                    : `в обычный сезон закупка окупается, если хранение дешевле ${num(r.s_star, 1)} ₸/кг в месяц.`) +
      (r.s_star10 < 0 ? " В худшие сезоны (1 из 10) — убыток даже при бесплатном хранении, из-за потерь при хранении."
                      : ` Даже в худшие сезоны (1 из 10) окупается при хранении дешевле ${num(r.s_star10, 1)} ₸/кг в месяц.`) +
      ` <span class="muted">Потери ${pc(r.loss)} — ${v.loss_status}.</span></p>`).join("");
    document.querySelector("#calcT tbody").innerHTML = rs.map(([v, r]) =>
      `<tr><td>${v.item_ru}</td><td>${num(r.volume_t, 0)}</td><td>${num(r.purchase_mln, 0)}</td><td>${pc(r.loss)} <small class="muted">— ${v.loss_status}</small></td>` +
      `<td>${num(r.saving_median_mln, 0)}</td><td>${num(r.saving_p10_mln, 0)} … ${num(r.saving_p90_mln, 0)}</td>` +
      `<td>${r.k_loss} из ${r.n_errors}</td></tr>`).join("");
  };
  [["cShare", v => { p.share = v; }, pc], ["cDisc", v => { p.discount = v; }, pc], ["cStor", v => { p.storage_kzt_kg_month = v; }, x => x + " ₸"],
   ...C.veg.map(veg => ["cLoss_" + veg.item, v => { p.loss[veg.item] = v; }, pc])].forEach(([id, set, fmt]) => {
    $(id).addEventListener("input", e => { set(+e.target.value); put(id + "V", fmt(+e.target.value)); render(); });
  });
  render();
}
function initPricesTenge(A) {
  const box = $("pricesBox");
  if (!A.prices_tenge || !box) return;
  const rows = A.prices_tenge.map(x => {
    const apr = x.path[x.path.length - 1];
    return `<tr><td>${x.item_ru}</td><td>${num(x.price_now, 0)} ₸/${x.unit}</td><td>${num(apr.point, 0)} ₸</td>` +
      `<td>${num(apr.lo80, 0)} … ${num(apr.hi80, 0)}</td></tr>`;
  }).join("");
  box.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Товар</th><th>Сейчас (${A.prices_tenge[0].price_month})</th>` +
    `<th>Конец апреля 2027</th><th>В 8 случаях из 10 (условно)</th></tr></thead><tbody>${rows}</tbody></table></div>` +
    `<p class="muted">Средние розничные цены БНС в Алматы × прогноз роста ИПЦ товара. Интервал условный: 12 прошлых прогнозов из октября. ` +
    `Говядина и молоко: рост розничной цены плохо совпадает с ИПЦ (корреляция ${num(A.prices_tenge.find(x => x.item === "beef").retail_vs_cpi_corr, 2)} и ` +
    `${num(A.prices_tenge.find(x => x.item === "milk").retail_vs_cpi_corr, 2)}) — прогноз в тенге для них менее надёжен.</p>`;
}

/* ---------- Шаг 8: сценарий курса, урожай (справочно), города. Подписи — решение команды (D22, D23) */
function initStep8(A) {
  const box = $("step8Box");
  if (!box) return;
  let h = "";
  if (A.scenarios) {
    const S = A.scenarios, x = S.x_star;
    h += `<h3>Если тенге подешевеет</h3><p>По оценке Нацбанка, обесценение тенге на 1% добавляет к ценам продуктов ` +
      `${num(S.beta.low, 2)}–${num(S.beta.high, 2)} п.п. за год. Прогноз весны дойдёт до порога ${pct(S.threshold, 2)} при девальвации ` +
      `около <b>${num(x.center, 0)}%</b> (${num(x.beta_high, 1)}–${num(x.beta_low, 1)}%). ` +
      `<span class="muted">Верхняя оценка эффекта: весь годовой перенос отнесён на январь–апрель; β для Казахстана, не для Алматы. ` +
      `По осторожной оценке (75-й процентиль) прогноз весны выше порога уже без девальвации.</span></p>`;
  }
  if (A.harvest) {
    const p = A.harvest.y2026.find(r => r.item === "potato");
    const on = A.harvest.moa_forecast_errors.filter(r => r.crop === "onion" && r.year === 2025);
    const lo = Math.min(...on.map(r => r.error_pct)), hi = Math.max(...on.map(r => r.error_pct));
    h += `<h3>Урожай (справочно)</h3>` +
      `<p>Урожай картофеля 2026: <b>${pp(p.growth_vs_bns2025_pct, 1).replace(" п.п.", "%")}</b> к окончательным данным БНС за 2025 ` +
      `<span class="muted">(МСХ сообщает ${pp(p.growth_vs_moa2025_pct, 1).replace(" п.п.", "%")} к своей оценке 2025). ` +
      `Справочный индикатор: связь урожая с весенними ценами картофеля слабая (7 сезонов, незначима), в прогноз и решение он не добавляется. ` +
      `По луку, моркови и капусте связь не подтвердилась (3 проверочных сезона).</span></p>` +
      `<p>Ноябрьским прогнозам урожая лука МСХ доверять осторожно: в 2025 году они были выше окончательных данных на ` +
      `${num(lo, 0)}–${num(hi, 0)}%. Окончательный урожай БНС выходит в конце января.</p>`;
  }
  if (A.cities) {
    const C = A.cities, bt = (c, m) => C.backtest.find(r => r.city === c && r.moment === m);
    const note = { almaty: "", astana: "модель без изменений не переносится, правило «всегда» устойчивее",
                   shymkent: "3 сезона, вывод не делаем" };
    const name = { almaty: "Алматы", astana: "Астана", shymkent: "Шымкент" };
    const rows = ["almaty", "astana", "shymkent"].map(c => {
      const r = bt(c, "nov");
      return `<tr><td>${name[c]}</td><td>${r.bad} из ${r.n} (${r.seasons})</td><td>${r.R2_loss}</td><td>${r.always_loss}</td><td>${note[c]}</td></tr>`;
    }).join("");
    const al = C.veg_prices.find(r => r.city === "Алматы"), n = C.veg_prices.filter(r => r.rank_sum).length;
    h += `<h3>Другие города</h3><p>Весны в Алматы, Астане и Шымкенте похожи (корреляция ${num(C.corr.almaty_astana, 2)}–${num(C.corr.astana_shymkent, 2)} — в основном за счёт шоковых лет: ` +
      `без них связь Алматы и Шымкента слабая (${num(C.corr_calm.almaty_shymkent, 2)})). ` +
      `Та же модель на ИПЦ каждого города, решение из ноября:</p>` +
      `<div class="table-wrap"><table><thead><tr><th>Город</th><th>Дорогих весен</th><th>Потеря правила q75</th><th>Потеря «всегда»</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` +
      `<p class="muted">Килограмм картофеля, лука, моркови и капусты в сумме стоил в Алматы ${num(al.sum_4veg_kzt, 0)} ₸ (${al.month}) — ` +
      `${num(al.rank_sum, 0)}-е место из ${n} городов (дешевле всего — ${C.veg_prices[0].city}, ${num(C.veg_prices[0].sum_4veg_kzt, 0)} ₸).</p>`;
  }
  box.innerHTML = h;
}
