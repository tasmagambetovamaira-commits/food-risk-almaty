/* Страница «Калькулятор». Та же формула, что src/calculator.py (проверка совпадения: tests/check_calculator.py, C1).
   Все входы — из data/calculator.js; пересчёт идёт в браузере при движении ползунков. */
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

loadArtifact().then(A => {
  const C = A.calculator, p = defaultCalcParams(C);
  const pc = x => Math.round(x * 100) + "%";
  const tag = t => `<span class="src ${/допущ|не установлено/.test(t) ? "src-a" : "src-p"}">${t}</span>`;
  const sl = (id, label, min, max, step, val, fmt, note) =>
    `<label class="calc-row"><span>${label}: <b id="${id}V">${fmt(val)}</b></span>` +
    `<input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${val}"><small class="muted">${note}</small></label>`;

  put("cVs5", C.vs_step5);
  $("cSliders").innerHTML =
    sl("cStor", "Хранение, ₸ за кг в месяц", 0, 30, 1, p.storage_kzt_kg_month, x => x + " ₸", tag("не установлено") + " по умолчанию 0; любое другое значение — условный сценарий") +
    sl("cShare", "Доля трёхмесячной потребности города", 0.1, 0.5, 0.05, p.share, pc, tag("опубликовано") + " " + C.sources.share) +
    sl("cDisc", "Скидка при закупке", 0, 0.3, 0.01, p.discount, pc, tag("наше допущение: по умолчанию 0") + " " + C.sources.discount) +
    C.veg.map(v => sl("cLoss_" + v.item, `Потери при хранении — ${v.item_ru.toLowerCase()}`, 0, C.defaults.loss_slider_max, 0.01,
      v.loss_default, pc, `${tag(v.loss_status)} по умолчанию ${pc(v.loss_default)}. Предел ползунка ${pc(C.defaults.loss_slider_max)} — не источник. От потерь зависит порог окупаемости.`)).join("");
  put("cNote", `${C.note} Хранение ${p.storage_months} мес. (октябрь → конец апреля) — ${C.sources.storage_months}. ` +
    `Коэффициент к объёму — ${num(p.coef, 2)} (${C.sources.coef}). Население — ${C.sources.population}.`);

  const render = () => {
    const rs = C.veg.map(v => [v, calcVeg(v, p)]);
    $("cHead").innerHTML = rs.map(([v, r]) => `<p class="calc-head"><b>${v.item_ru}:</b> ` +
      (r.s_star < 0 ? "в обычный сезон закупка не окупается даже при бесплатном хранении."
                    : `в обычный сезон закупка окупается, если хранение дешевле <b class="hl">${num(r.s_star, 1)} ₸/кг в месяц</b>.`) +
      (r.s_star10 < 0 ? " В худшие сезоны (1 из 10) — убыток даже при бесплатном хранении, из-за потерь при хранении."
                      : ` Даже в худшие сезоны (1 из 10) окупается при хранении дешевле ${num(r.s_star10, 1)} ₸/кг в месяц.`) +
      ` <small class="muted">Потери ${pc(r.loss)} — ${v.loss_status}.</small></p>`).join("");
    $("cT").innerHTML = rs.map(([v, r]) =>
      `<tr><td>${v.item_ru}</td><td>${num(r.volume_t, 0)}</td><td>${num(r.purchase_mln, 0)}</td><td>${pc(r.loss)} <small class="muted">— ${v.loss_status}</small></td>` +
      `<td>${num(r.saving_median_mln, 0)}</td><td>${num(r.saving_p10_mln, 0)} … ${num(r.saving_p90_mln, 0)}</td>` +
      `<td>${r.k_loss} из ${r.n_errors}</td></tr>`).join("");
    put("cStorNow", `при хранении ${p.storage_kzt_kg_month} ₸/кг в месяц`);
  };
  [["cShare", v => { p.share = v; }, pc], ["cDisc", v => { p.discount = v; }, pc], ["cStor", v => { p.storage_kzt_kg_month = v; }, x => x + " ₸"],
   ...C.veg.map(veg => ["cLoss_" + veg.item, v => { p.loss[veg.item] = v; }, pc])].forEach(([id, set, fmt]) => {
    $(id).addEventListener("input", e => { set(+e.target.value); put(id + "V", fmt(+e.target.value)); render(); });
  });
  render();
}).catch(showLoadError);
