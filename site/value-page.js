/* Страница «Ценность»: правила решения против «всегда» и «никогда», кривая ценности, лучшее правило по товарам,
   светофор как сигнал, города. Все числа — из data/core.js и data/value.js. */
const MOMENT_RU = { nov: "ноябрь (данные по октябрь) — основной", oct_early: "октябрь (данные по сентябрь) — проверка устойчивости",
                    jan: "январь (данные по декабрь)", feb: "февраль (данные по январь) — обновление из пререгистрации" };
const CITY_RU = { almaty: "Алматы", astana: "Астана", shymkent: "Шымкент" };
const CITY_NOTE = { almaty: "", astana: "модель без изменений не переносится, правило «всегда» устойчивее", shymkent: "3 сезона, вывод не делаем" };

function curveChart(svg, VC, series, alpha) {
  clearSvg(svg);
  const W = widthOf(svg), H = W < 520 ? 220 : 260, L = 34, R = 10, T = 12, B = 30, lo = -1.5, hi = 1;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const xs = VC.alphas, x = a => L + (a - xs[0]) / (xs[xs.length - 1] - xs[0]) * (W - L - R), y = v => T + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (H - T - B);
  for (let t = lo; t <= hi; t += 0.5) {
    el("line", { x1: L, x2: W - R, y1: y(t), y2: y(t), stroke: t === 0 ? C.axis : C.grid }, svg);
    el("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end", style: "font-size:11px" }, svg, num(t, 1));
  }
  [xs[0], alpha, xs[Math.floor(xs.length / 2)], xs[xs.length - 1]].forEach(a => el("text", { x: x(a), y: H - 10, "text-anchor": "middle", style: "font-size:11px" }, svg, num(a, 2)));
  el("line", { x1: x(alpha), x2: x(alpha), y1: T, y2: H - B, stroke: C.carrot, "stroke-dasharray": "5 4" }, svg);
  el("text", { x: x(alpha) + 5, y: T + 10, style: "font-size:11px;font-weight:600;fill:" + C.carrot }, svg, "наше 3:1");
  CURVES.forEach(c => {
    const k = VC.curves.find(z => z.series === series && z.moment === c.m && z.rule === c.r);
    if (!k) return;
    el("polyline", { points: k.V.map((v, i) => `${x(xs[i])},${y(v)}`).join(" "), fill: "none", stroke: c.col, "stroke-width": 2.2, "stroke-dasharray": c.dash }, svg);
    const iMax = k.V.indexOf(Math.max(...k.V));         // подпись у максимума кривой
    el("text", { x: x(xs[iMax]), y: y(k.V[iMax]) - 6 - CURVES.indexOf(c) * 12, "text-anchor": "middle", style: "font-size:11px;font-weight:700;fill:" + c.col }, svg, c.tag);
  });
}
/* Линии различаются не только цветом: узор линии и подпись прямо на графике (проверка №9) */
const CURVES = [{ m: "nov", r: "R2", col: "#F26B1D", dash: "", tag: "ноябрь", label: "осторожная оценка, ноябрь — сплошная" },
                { m: "feb", r: "R2", col: "#5AAEE8", dash: "8 4", tag: "февраль", label: "осторожная оценка, февраль — штрих" },
                { m: "feb", r: "R1", col: "#E9EDF1", dash: "2 3", tag: "точка", label: "точечный прогноз, февраль — пунктир" }];

loadArtifact().then(A => {
  const V = A.decision_value, H = A.headline, N = H.value_nov, F = H.value_feb, FN = H.value_food_nov;
  put("vConcl", `В ноябре решение по осторожной оценке не лучше правила «всегда закупать»: по 12 рядам ${N.r2_loss} против ${N.always_loss}, для продуктов в целом — ничья (${FN.R2} = ${FN.always}). ` +
    `В феврале, когда известен январь, потерь на ${num(F.gain_vs_always_pct, 0)}% меньше (${F.r2_loss} против ${F.always_loss}), но это девять сезонов — вывод неустойчивый. ` +
    `Против «никогда не закупать» осторожная оценка снижает потери примерно на ${num(N.gain_vs_never_pct, 0)}% (${N.r2_loss} против ${N.never_loss}) — но сравнивать честно со «всегда»: без всякой модели закупать всегда рационально.`);
  put("vRulesLead", `Весны ${V.seasons}, 12 рядов (продукты в целом и 11 товаров), ${N.n} случаев. Потеря = ${V.loss_under} × пропущенные дорогие весны + ${V.loss_over} × ложные тревоги. ${V.alpha_note}`);

  const tbl = m => {
    const t = (rows, v) => Object.fromEntries(rows.filter(x => x.moment === m && x.threshold_variant === v).map(x => [x.rule, x]));
    const a = t(V.all_series, "T_excl"), f = t(V.food, "T_excl"), aa = t(V.all_series, "T_all");
    const sg = v => v > 0 ? "+" + v : v === 0 ? "0" : "−" + Math.abs(v);
    $("tRules").innerHTML = ["R2", "R1", "R0", "always", "never"].map(r => `<tr class="${r === "R2" ? "ours" : ""}"><td>${RULE_RU[r]}</td>` +
      `<td>${a[r].loss} <small class="muted">(с порогом по всем веснам ${aa[r].loss})</small></td><td>${r === "always" ? "—" : sg(a[r].loss_minus_always)}</td><td>${r === "never" ? "—" : sg(a[r].loss_minus_never)}</td>` +
      `<td>${f[r].loss}</td><td>${f[r].hits} / ${f[r].false_alarms} / ${f[r].misses}</td></tr>`).join("");
    put("vMomentNote", `Момент решения: ${MOMENT_RU[m]}. Частота дорогих весен по 12 рядам — ${num(a.R2.s, 2)}, у продуктов в целом — ${num(f.R2.s, 2)}: обе больше ${num(V.alpha, 2)}, поэтому эталон — «всегда закупать».`);
    document.querySelectorAll(".seg button").forEach(b => b.setAttribute("aria-pressed", b.dataset.m === m));
  };
  document.querySelectorAll(".seg button").forEach(b => b.addEventListener("click", () => tbl(b.dataset.m)));
  tbl(V.main_moment);
  put("vRulesNote", `Порог дорогой весны для каждого года считается только по прошлым спокойным веснам (основной вариант). Исключение шоковых лет — взгляд задним числом; с порогом по всем прошлым веснам (в скобках) вывод тот же. Минус — правило лучше эталона.`);

  // Кривая ценности
  put("vCurveLead", `Соотношение «стоимость закупки / потеря от пропуска» мы приняли 1 к 4 (потеря 3:1). Если оно другое, ценность правил меняется. ` +
    `Ценность 1 — идеальный прогноз, 0 — не лучше лучшего из «всегда» и «никогда», ниже нуля — хуже.`);
  const draw = () => { curveChart($("chVfood"), V.value_curve, "food", V.alpha); curveChart($("chVall"), V.value_curve, "ALL", V.alpha); };
  draw(); redraw(draw);
  $("vLegend").innerHTML = CURVES.map(c => `<span><svg width="30" height="10" aria-hidden="true" style="display:inline-block;vertical-align:middle;margin-right:6px"><line x1="1" x2="29" y1="5" y2="5" stroke="${c.col}" stroke-width="3" stroke-dasharray="${c.dash}"/></svg>${c.label}</span>`).join("");
  put("vCurveNote", `Порог — по прошлым спокойным веснам; весны ${V.seasons}. Значения ниже ${num(-1.5, 1)} обрезаны. Полная кривая (все правила и моменты) — outputs/value_curve.csv.`);

  // Лучшее правило
  const br = V.best_rule_nov, ser = [...new Set(br.map(x => x.series))];
  put("vBestLead", `Решение из ноября. Какое правило дало меньше всего потерь на веснах ${V.seasons}; при равных потерях — все. «Всегда» или осторожная оценка выигрывают у большинства рядов.`);
  $("tBest").innerHTML = ser.map(s => {
    const e = br.find(x => x.series === s && x.threshold_variant === "T_excl"), a = br.find(x => x.series === s && x.threshold_variant === "T_all");
    return `<tr class="${s === "food" ? "ours" : ""}"><td>${s === "food" ? "Продукты в целом" : e.series_ru}</td><td>${e.bad} из ${e.n}</td>` +
      `<td>${ruleList(e.best_rules)} <small class="muted">(${e.best_loss})</small></td><td>${ruleList(a.best_rules)} <small class="muted">(${a.best_loss})</small></td></tr>`;
  }).join("");

  // Светофор как сигнал
  const ia = A.ifpa_signal_brief.find(x => x.series === "ALL");
  put("vIfpa", `Красный светофор в октябре как сигнал дорогой весны (${ia.seasons}, ${ia.n_seasons} случаев по 12 рядам): поймано ${ia.ifpa_oct_hits} из ${ia.bad_seasons} дорогих весен, ` +
    `потеря ${ia.ifpa_oct_loss_3to1} — хуже, чем «никогда не закупать» (${ia.never_loss_3to1}), и хуже осторожной оценки (${ia.q75_loss_3to1}). ` +
    `Поэтому светофор показан как описание текущих цен (на странице «Продукты»), а в решение не входит.`);

  // Города
  const Cc = A.cities;
  put("vCitiesLead", `Весны в Алматы, Астане и Шымкенте похожи (корреляция ${num(Cc.corr.almaty_astana, 2)}–${num(Cc.corr.astana_shymkent, 2)}) — в основном за счёт шоковых лет: ` +
    `без них связь Алматы и Шымкента слабая (${num(Cc.corr_calm.almaty_shymkent, 2)}). Та же модель на ИПЦ каждого города, решение из ноября, порог — свой у каждого города:`);
  $("tCities").innerHTML = ["almaty", "astana", "shymkent"].map(c => {
    const r = Cc.backtest.find(x => x.city === c && x.moment === "nov");
    return `<tr class="${c === "almaty" ? "ours" : ""}"><td>${CITY_RU[c]}</td><td>${r.bad} из ${r.n} (${r.seasons})</td><td>${r.R2_loss}</td><td>${r.always_loss}</td><td>${CITY_NOTE[c]}</td></tr>`;
  }).join("");
  const vp = Cc.veg_prices;
  put("vVegSum", `Цены четырёх овощей по ${vp.filter(x => x.rank_sum).length} городам, ${monthName(vp[0].month)}`);
  $("tVeg").innerHTML = vp.map(r => `<tr class="${r.city === "Алматы" ? "ours" : ""}"><td>${r.city}</td>` +
    ["potato", "onion", "carrot", "cabbage", "sum_4veg_kzt"].map(k => `<td>${num(r[k], 0)}</td>`).join("") + `<td>${r.rank_sum ? num(r.rank_sum, 0) : "—"}</td></tr>`).join("");
}).catch(showLoadError);
