/* Страница «Продукты»: 4 овоща крупно, 7 товаров и продукты в целом таблицей. Все числа — из data/core.js и data/products.js. */
const VEG4 = ["potato", "onion", "carrot", "cabbage"];
const LIGHT = { red: ["#F26B1D", "аномально высокий рост"], yellow: ["#E8B33C", "умеренно высокий рост"], green: ["#5FCFA3", "норма"] };

function lightHtml(L) {
  if (!L) return "нет данных";
  const [c, t] = LIGHT[L.color];
  return `<span class="dot" style="background:${c}" aria-hidden="true"></span>${t} <small class="muted">(${num(L.ifpa, 2)} σ)</small>`;
}
function bestRule(X, s, v = "T_excl") {
  const b = X.best_rule.find(r => r.series === s && r.threshold_variant === v);
  return b ? `${ruleList(b.best_rules)} <small class="muted">(потеря ${b.best_loss}; дорогих весен ${b.bad} из ${b.n})</small>` : "—";
}
function priceCells(p) {
  const apr = p.path[p.path.length - 1];
  return [`${num(p.price_now, 0)} ₸/${p.unit}`, `${num(apr.point, 0)} ₸ <small class="muted">(${num(apr.lo80, 0)} … ${num(apr.hi80, 0)})</small>`];
}
function springCell(F) {
  return `${pct(F.janapr_point, 1)} / ${pct(F.janapr_q75, 1)} / ${pct(F.threshold_item, 1)}` +
    (F.signal_q75 ? ` <span class="flag">осторожная выше порога</span>` : "");
}

loadArtifact().then(A => {
  const F = Object.fromEntries(A.item_forecasts.map(x => [x.item, x]));
  const P = Object.fromEntries(A.prices_tenge.map(x => [x.item, x]));
  const L = Object.fromEntries(A.ifpa_latest.map(x => [x.series, x]));
  const X = A.products_extra, SS = Object.fromEntries(X.s_star.map(x => [x.item, x]));
  const NC = Object.fromEntries(A.nowcast.items.map(x => [x.item, x]));
  const NU = Object.fromEntries(A.nowcast.items_not_useful.map(x => [x.item, x]));
  const HV = A.harvest, D = A.decision, ifMonth = monthName(A.ifpa_latest[0].month);

  const top = [...A.item_forecasts].sort((a, b) => b.janapr_point - a.janapr_point);
  const red = A.ifpa_latest.filter(x => x.color === "red").map(x => x.series_ru.toLowerCase());
  put("pConcl", `Сильнее всего весной 2027 подорожают овощи: по прогнозу ${top.slice(0, 2).map(t => `${t.item_ru.toLowerCase()} — на ${pct(t.janapr_point, 0)}`).join(", ")} за январь–апрель. ` +
    `Прогнозы по овощам неточные (широкие интервалы), поэтому решение о закупке зависит от стоимости хранения. ` +
    `Светофор цен (${ifMonth}) красный ${red.length ? "у: " + red.join(", ") : "ни у одного ряда"}.`);
  put("pVegLead", `Цены — средние розничные цены БНС в Алматы за ${monthName(P.potato.price_month)}; прогнозы — по данным до той же даты. Интервалы и «окупаемость» опираются на 12 прошлых сезонов — оценки грубые (условно).`);

  $("vegGrid").innerHTML = VEG4.map(k => {
    const f = F[k], p = P[k], s = SS[k], n = NC[k], u = NU[k], [now, apr] = priceCells(p);
    let nowcast;
    if (n) nowcast = `${pct(n.point, 1)} <small class="muted">(${num(n.lo80, 1)} … ${num(n.hi80, 1)}, условно)</small> — <span class="ok">используется</span>` +
      (n.low_confidence ? ` <span class="flag">низкая уверенность: ${n.low_confidence}</span>` : "");
    else if (u) nowcast = `${pct(u.reference_point, 1)} <small class="muted">справочно</small> — <span class="flag">не используется</span>: мост точнее модели, но не прошёл проверку остатков`;
    else nowcast = "—";
    const pay = (s.s_star < 0 ? "не окупается даже при бесплатном хранении" : `хранение дешевле <b>${num(s.s_star, 1)} ₸/кг в месяц</b>`) +
      `<br><small class="muted">в худшие сезоны (1 из 10): ${s.s_star10 < 0 ? "убыток даже при бесплатном хранении" : `окупается при хранении дешевле ${num(s.s_star10, 1)} ₸/кг`}; убыток в ${s.k_loss} из ${s.n_errors} прошлых сезонов при бесплатном хранении</small>`;
    let extra = "";
    if (k === "potato" && HV) {
      const h = HV.y2026.find(r => r.item === "potato");
      extra = `<p class="veg-note">Урожай картофеля 2026 (справочно): ${pp(h.growth_vs_bns2025_pct, 1).replace(" п.п.", "%")} к окончательным данным БНС за 2025; МСХ сообщает ${pp(h.growth_vs_moa2025_pct, 1).replace(" п.п.", "%")} к своей оценке. Связь урожая с весенней ценой слабая — в прогноз не добавляется.</p>`;
    }
    if (k === "onion" && HV) {
      const on = HV.moa_forecast_errors.filter(r => r.crop === "onion" && r.year === 2025);
      extra = `<p class="veg-note">Ноябрьским прогнозам урожая лука МСХ доверять осторожно: в 2025 году они были выше окончательных данных на ${num(Math.min(...on.map(r => r.error_pct)), 0)}–${num(Math.max(...on.map(r => r.error_pct)), 0)}%.</p>`;
    }
    return `<article class="veg" aria-labelledby="v_${k}"><h3 id="v_${k}">${f.item_ru}</h3><dl>
      <div><dt>Цена сейчас</dt><dd class="big">${now}</dd></div>
      <div><dt>Конец апреля 2027, в 8 случаях из 10 (условно)</dt><dd class="big">${apr}</dd></div>
      <div><dt>Весна 2027 (ИПЦ, январь–апрель): прогноз / осторожно / порог</dt><dd>${springCell(f)}</dd></div>
      <div><dt>Светофор, ${ifMonth} (описательный)</dt><dd>${lightHtml(L[k])}</dd></div>
      <div><dt>Наукаст ноября по недельным ценам</dt><dd>${nowcast}</dd></div>
      <div><dt>Лучшее правило решения, 2018–2026</dt><dd>${bestRule(X, k)}</dd></div>
      <div class="wide"><dt>Закупка впрок окупается, если</dt><dd>${pay} · <a href="calculator.html">калькулятор</a></dd></div>
    </dl>${extra}</article>`;
  }).join("");

  const others = A.item_forecasts.filter(x => !VEG4.includes(x.item));
  const rows = others.map(f => {
    const p = P[f.item], [now, apr] = priceCells(p);
    return `<tr><td>${f.item_ru}${p.retail_diverges ? ` <span class="flag">розница расходится с ИПЦ</span>` : ""}</td><td>${now}</td><td>${apr}</td>` +
      `<td>${springCell(f)}</td><td>${lightHtml(L[f.item])}</td><td>${bestRule(X, f.item)}</td></tr>`;
  });
  rows.push(`<tr class="ours"><td>Продукты в целом</td><td>—</td><td>—</td>` +
    `<td>${pct(D.janapr_forecast, 1)} / ${pct(D.janapr_q75, 1)} / ${pct(D.threshold, 1)}${D.signal_q75 ? ` <span class="flag">осторожная выше порога</span>` : ""}</td>` +
    `<td>${lightHtml(L.food)}</td><td>${bestRule(X, "food")}</td></tr>`);
  $("tItems").innerHTML = rows.join("");
  const div = A.prices_tenge.filter(x => x.retail_diverges);
  put("pItemsNote", `Розничная цена в тенге для ${div.map(x => `${x.item_ru.toLowerCase()} (корреляция роста с ИПЦ ${num(x.retail_vs_cpi_corr, 2)})`).join(" и ")} плохо совпадает с ИПЦ товара — прогноз в тенге для них менее надёжен. ` +
    `Лучшее правило — с порогом по прошлым спокойным веснам; с порогом по всем веснам — на странице «Ценность».`);
}).catch(showLoadError);
