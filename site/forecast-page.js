/* Страница «Прогноз»: весна против порога, Reality Check (заморожен), наукаст корзины, сравнение моделей, курс.
   Все числа — из site/data/core.js и site/data/forecast.js. */
function fanChart(svg, A) {
  const D = A.decision, P = A.season_path;
  clearSvg(svg);
  const W = widthOf(svg), H = W < 520 ? 240 : 300, L = 36, R = W < 520 ? 96 : 150, T = 16, B = 30;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const hi = Math.ceil(D.janapr_hi80 + 0.5), lo = Math.min(0, Math.floor(D.janapr_lo80 - 1));
  const xs = ["", ...P.map(p => MON3[+p.month.slice(5) - 1])];
  const x = i => L + i * (W - L - R) / (xs.length - 1), y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  for (let t = lo; t <= hi; t += 1) {
    el("line", { x1: L, x2: W - R + 20, y1: y(t), y2: y(t), stroke: C.grid }, svg);
    el("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end", style: "font-size:11px" }, svg, num(t, 0));
  }
  xs.forEach((m, i) => el("text", { x: x(i), y: H - 8, "text-anchor": "middle", style: "font-size:11px" }, svg, i === 0 ? "дек" : m));
  const xe = x(xs.length - 1);
  el("rect", { x: xe - 9, y: y(D.janapr_hi80), width: 18, height: y(D.janapr_lo80) - y(D.janapr_hi80), fill: C.band, stroke: C.steppe, rx: 3 }, svg);
  el("line", { x1: L, x2: W - R + 20, y1: y(D.threshold), y2: y(D.threshold), stroke: C.carrot, "stroke-dasharray": "6 5", "stroke-width": 1.6 }, svg);
  el("polyline", { points: [[x(0), y(0)], ...P.map((p, i) => [x(i + 1), y(p.cum_point)])].map(q => q.join(",")).join(" "), fill: "none", stroke: "#fff", "stroke-width": 2.2 }, svg);
  P.forEach((p, i) => el("circle", { cx: x(i + 1), cy: y(p.cum_point), r: 3.5, fill: "#fff" }, svg));
  el("line", { x1: xe - 13, x2: xe + 13, y1: y(D.janapr_q75), y2: y(D.janapr_q75), stroke: C.carrot, "stroke-width": 3 }, svg);
  const tx = xe + 18, f = "font-size:12px;font-weight:600;fill:";
  el("text", { x: tx, y: y(D.janapr_q75) + 4, style: f + C.carrot }, svg, `${pct(D.janapr_q75, 2)} осторожная`);
  el("text", { x: tx, y: y(D.janapr_forecast) + 4, style: f + "#fff" }, svg, `${pct(D.janapr_forecast, 2)} прогноз`);
  el("text", { x: tx, y: y(D.janapr_hi80) + 4, style: f + C.bandText }, svg, `${pct(D.janapr_hi80, 1)}`);
  el("text", { x: tx, y: y(D.janapr_lo80) + 4, style: f + C.bandText }, svg, `${pct(D.janapr_lo80, 1)}`);
  el("text", { x: L + 6, y: y(D.threshold) - 7, style: f + C.carrot }, svg, `порог ${pct(D.threshold, 2)}`);
}

loadArtifact().then(A => {
  const D = A.decision, SE = A.season_errors.oct, H = A.headline, N = A.nowcast, S = A.scenarios;
  const yes = b => b ? "да" : "нет";
  put("fConcl", `Весна 2027 скорее обычная: прогноз роста цен на продукты в Алматы за январь–апрель — ${pct(D.janapr_forecast, 2)} при пороге ${pct(D.threshold, 2)}. ` +
    `Но осторожная оценка — ${pct(D.janapr_q75, 2)}, выше порога. Прогноз на ноябрь заморожен ${dmy(A.meta.frozen)}: ${pct(H.frozen_nov.point, 2)}.`);

  // 1. Весна против порога
  put("fSeasonLead", `Белая линия — сколько цены наберут к концу каждого месяца, если весна пойдёт как обычно. Интервал «8 из 10» и осторожную оценку можно посчитать только для сезона целиком: они построены по ${SE.n} прошлым ошибкам прогноза сезона, сделанного в октябре.`);
  put("fFanCap", `Голубая полоса — в 8 случаях из 10 рост за январь–апрель будет в ней (по ${SE.n} прошлым сезонам — оценка грубая). Оранжевая черта — осторожная оценка (75-й процентиль). Данные по ${monthName(A.meta.data_through)}; модель — сезонная авторегрессия.`);
  const draw = () => fanChart($("chFan"), A);
  draw(); redraw(draw);
  $("tSeason").innerHTML = [
    ["Прогноз (если весна как обычно)", pct(D.janapr_forecast, 2), yes(D.janapr_forecast > D.threshold)],
    ["В 8 случаях из 10", `${pct(D.janapr_lo80, 2)} … ${pct(D.janapr_hi80, 2)}`, "порог внутри"],
    ["Осторожная оценка (75-й процентиль)", pct(D.janapr_q75, 2), yes(D.signal_q75)],
    ["Порог дорогой весны", pct(D.threshold, 2), "—"]]
    .map((r, i) => `<tr${i === 2 ? ' class="ours"' : ""}><td>${r[0]}</td><td>${r[1]}</td><td>${r[2]}</td></tr>`).join("");

  // 2. Reality Check — замороженные числа, только показ
  put("fRCLead", `Эти числа записаны ${dmy(A.meta.frozen)}, до публикации ИПЦ за ноябрь, и не меняются: время записи видно в истории репозитория (prereg/prereg.md). Главная проверка — сезонная авторегрессия по Алматы.`);
  const tpr = document.querySelector("#tPrereg tbody");
  ["ar1_seasonal", "sarima", "climatology", "seasonal_naive"].forEach(k => {
    const a = A.prereg.find(p => p.region === "almaty" && p.model === k), r = A.prereg.find(p => p.region === "rk" && p.model === k);
    if (!a) return;
    tpr.insertAdjacentHTML("beforeend", `<tr class="${k === "ar1_seasonal" ? "ours" : ""}"><td>${MODEL_RU[k]}${k === "ar1_seasonal" ? " — основная" : ""}</td>` +
      `<td>${pct(a.nov2026_point, 2)}</td><td>${num(a.nov2026_lo80, 2)} … ${num(a.nov2026_hi80, 2)}</td><td>${r ? pct(r.nov2026_point, 2) : "—"}</td></tr>`);
  });
  const nb = N.latest.find(x => x.chosen);
  tpr.insertAdjacentHTML("beforeend", `<tr><td>Наукаст по недельным ценам <span class="tag-exp">экспериментально</span></td>` +
    `<td>${pct(nb.point, 2)}</td><td>${num(nb.lo80, 2)} … ${num(nb.hi80, 2)} <small class="muted">условно</small></td><td>—</td></tr>`);

  // 2а. Факт ноября: появляется, когда src/reality_check_run.py записал разбор (протокол prereg/reality_check_protocol.md)
  const RC = A.reality_check;
  if (!RC.actual) {
    put("rcWaitText", `Факт за ${monthName(RC.month)} ещё не опубликован. По календарю БНС таблица «${RC.expected.release}» выходит ${dmy(RC.expected.date)}. ` +
      `${RC.expected.basis} (календарь проверен ${dmy(RC.expected.checked)}). Как будет разобрана ошибка, записано заранее: ${RC.protocol}. Замороженные числа выше не меняются.`);
  } else {
    $("rcWait").hidden = true; $("rcFact").hidden = false;
    const main = RC.rows.find(x => x.block === "food_almaty" && x.model === "ar1_seasonal");
    put("rcLead", `Факт: цены на продукты в Алматы за ${monthName(RC.month)} ${main.fact >= 0 ? "выросли" : "снизились"} на ${pct(Math.abs(main.fact), 1)}. Замороженный прогноз — ${pct(main.point, 2)} ` +
      `[${num(main.lo80, 2)}; ${num(main.hi80, 2)}]: факт ${main.hit ? "внутри интервала — согласуется с моделью" : "вне интервала — причина разбирается по списку из протокола"}. ` +
      `Ошибка ${num(main.error, 2)} п.п. (${main.error > 0 ? "модель недооценила рост" : "модель переоценила рост"}). Одна точка мало говорит о качестве модели.`);
    const reg = { almaty: "Алматы", rk: "Казахстан" };
    const label = x => x.block === "veg" ? `${x.series_ru}: ${MODEL_RU.bridge_veg}${x.useful ? "" : " — только для справки"}`
      : `Продукты, ${reg[x.region]}: ${MODEL_RU[x.model] || x.model}${x.model === "ar1_seasonal" ? " — основная, заморожена" : ""}${x.ranked ? "" : " (экспериментально)"}`;
    const place = x => x.ranked ? `${x.rank_abs}-е из 4` : (x.rank_ref ? `вне зачёта (было бы ${x.rank_ref}-м)` : "—");
    $("tRCFact").querySelector("tbody").innerHTML = RC.rows.map(x =>
      `<tr class="${x.block === "food_almaty" && x.model === "ar1_seasonal" ? "ours" : ""}"><td>${label(x)}</td><td>${pct(x.point, 2)}</td>` +
      `<td>${num(x.lo80, 2)} … ${num(x.hi80, 2)}</td><td>${pct(x.fact, 1)}</td><td>${num(x.error, 2)}</td><td>${x.hit ? "да" : "нет"}</td>` +
      `<td>${num(x.loss, 2)}</td><td>${place(x)}</td></tr>`).join("");
    const fz = RC.season.find(v => v.version === "frozen"), nw = RC.season.find(v => v.version === "after_fact");
    put("rcSeasonLead", `Прогноз весны пересчитан с учётом факта как новая версия; замороженная версия остаётся. Модель, порог и правило решения из одной точки не меняются.`);
    $("tRCSeason").querySelector("tbody").innerHTML = [[fz, "замороженная"], [nw, "после факта"]].map(([v, t]) =>
      `<tr class="${v.version === "after_fact" ? "ours" : ""}"><td>${t}</td><td>${monthName(v.data_through)}</td><td>${pct(v.point, 2)}</td><td>${pct(v.q75, 2)}</td><td>${v.above ? "да" : "нет"} (порог ${pct(v.threshold, 2)})</td></tr>`).join("");
    put("rcNote", `Разбор посчитан ${dmy(RC.run_date)}. Пересмотров прошлых месяцев: ${RC.revisions}. ` +
      `Курс тенге за месяц: ${RC.fx.status === "есть" ? pct(RC.fx.change_pct, 2) : "не установлено"}. Черновик разбора с выводами команды — ${RC.postmortem}.`);
  }

  // 3. Наукаст корзины
  const q = Object.fromEntries(N.quality_oos.map(x => [x.model, x]));
  put("fNowLead", `По недельным ценам 10 социально значимых продуктов (${N.weeks_used}) ноябрь оценивается в ${pct(nb.point, 2)} [${num(nb.lo80, 2)}; ${num(nb.hi80, 2)}]. ` +
    `Это эксперимент: на проверке ${N.oos_months} наукаст был не точнее нашей модели, поэтому для проверки в реальном времени остаётся замороженный прогноз.`);
  $("tNowQ").innerHTML = [nb.model, "ar1_seasonal"].map(k => `<tr${k === "ar1_seasonal" ? ' class="ours"' : ""}><td>${MODEL_RU[k]}${k === nb.model ? " (выбран по правилу)" : ""}</td><td>${num(q[k].mae, 2)}</td><td>${num(q[k].asym_loss, 2)}</td></tr>`).join("");
  put("fNowNote", `${N.basis}. Интервал условный: всего ${N.quality_oos[0].n} проверок вне выборки. ${N.note}`);
  $("tRagged").innerHTML = N.ragged_edge_mae.filter(r => r.model === N.chosen_model)
    .map(r => `<tr><td>${r.weeks === "все" ? "все" : r.weeks}</td><td>${num(r.mae, 2)}</td></tr>`).join("");

  // 4. Сравнение моделей
  const QH = Object.fromEntries(A.quality_h1.map(m => [m.model, m]));
  put("fModelsLead", `Каждый месяц с 2014 года модели получали только прошлые данные, и прогноз на месяц вперёд сравнивался с фактом. ` +
    `Сезонная авторегрессия точнее простых способов; среднее моделей немного точнее её на месяц вперёд, но не на сезоне.`);
  $("tQ").innerHTML = [...A.quality_h1].sort((a, b) => a.asym_loss - b.asym_loss).map(m =>
    `<tr class="${m.model === "ar1_seasonal" ? "ours" : ""}"><td>${MODEL_RU[m.model] || m.model}${m.model === "ar1_seasonal" ? " — основная" : ""}</td>` +
    `<td>${num(m.mae, 2)}</td><td>${num(m.asym_loss, 2)}</td><td>${Math.round(m.coverage80 * 100)}%</td></tr>`).join("");
  const mc = Object.fromEntries(A.models_compare.map(m => [m.h, m]));
  $("tDM").innerHTML = [
    ["Потеря 3:1: среднее / авторегрессия", m => `${num(m.loss_combo, 2)} / ${num(m.loss_ar1, 2)}`],
    ["Разница", m => `${num(m.combo_vs_ar1_pct, 1)}%`],
    ["p (Диболд–Мариано)", m => num(m.dm_pvalue, 3)]]
    .map(([t, f]) => `<tr><td>${t}</td><td>${f(mc[1])}</td><td>${f(mc[3])}</td></tr>`).join("");

  // 5. Курс
  const x = S.x_star;
  put("fFxLead", `По оценке Нацбанка, обесценение тенге на 1% добавляет к ценам продуктов ${num(S.beta.low, 2)}–${num(S.beta.high, 2)} п.п. за год. ` +
    `Прогноз весны дойдёт до порога при ослаблении тенге примерно на ${num(x.center, 0)}% (${num(x.beta_high, 1)}–${num(x.beta_low, 1)}%). ` +
    `Осторожная оценка выше порога уже без девальвации.`);
  $("tFx").innerHTML = S.table.map(r => `<tr${r.point > S.threshold ? ' class="ours"' : ""}><td>${r.devaluation_pct}%</td><td>${pct(r.point, 2)}</td>` +
    `<td>${num(r.lo80, 1)} … ${num(r.hi80, 1)}</td><td>${pct(r.q75, 2)}</td><td>${r.point > S.threshold ? "да" : "нет"}</td></tr>`).join("");
  put("fFxNote", `Верхняя оценка эффекта: ${S.assumptions.join("; ")}. Источник: ${S.source}.`);
}).catch(showLoadError);
