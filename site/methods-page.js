/* Страница «Методы». Числа и списки — из data/core.js и data/methods.js (реестр данных, индекс решений,
   заголовки аудита данных и red-team memo собирает src/export_artifact.py из файлов репозитория). */
loadArtifact().then(A => {
  const M = A.model, B = A.backtest_info;
  put("mPhi", `Оценки на данных по ${monthName(A.meta.data_through)}: φ = ${num(M.phi, 2)} — около ${Math.round(M.phi * 100)}% «сюрприза» переходит в следующий месяц; ` +
    `норма — от ${pct(Math.min(...M.m), 2)} (${MONTHS[M.m.indexOf(Math.min(...M.m))]}) до ${pct(Math.max(...M.m), 2)} (${MONTHS[M.m.indexOf(Math.max(...M.m))]}) в месяц.`);
  put("mSrcSum", `Все источники (${A.sources.length})`);
  $("tSrc").innerHTML = A.sources.map(s => `<tr><td>${s.id}</td><td>${s.series}</td><td>${s.url && s.url.startsWith("http") ? `<a href="${s.url}">${s.source}</a>` : s.source}</td><td>${s.downloaded}</td></tr>`).join("");
  put("mBtText", `С ${monthName(B.first_origin)} каждый месяц модели получали только данные до этого месяца, переоценивались и давали прогноз на ${B.horizon_months} месяцев вперёд (${B.n_origins_h1} прогнозов на месяц). ` +
    `Ошибки сравнивались с фактом; потеря — ${B.loss_under} за недооценку и ${B.loss_over} за переоценку. Интервал «8 из 10» строится по прошлым ошибкам — только когда их не меньше ${B.min_past_errors}.`);
  const Q = Object.fromEntries(A.quality_h1.map(q => [q.model, q]));
  $("tDiag").innerHTML = A.diagnostics.map(d => `<tr class="${d.model === "ar1_seasonal" ? "ours" : ""}"><td>${MODEL_RU[d.model] || d.model} <small class="muted">(${d.model})</small></td>` +
    `<td>${num(d.lb12_p, 3)}</td><td>${d.passes_lb12 ? "да" : "нет"}</td><td>${num(d.asym_loss_h1, 2)}</td></tr>`).join("");
  const s = Q.sarima, a = Q.ar1_seasonal;
  put("mRuleRes", `Итог: проходят сезонная авторегрессия, SARIMA и вариант с курсом. SARIMA по потере лучше на ${num((a.asym_loss / s.asym_loss - 1) * 100, 1)}% — меньше 5%, поэтому выбрана более простая сезонная авторегрессия. Экспоненциальное сглаживание проверку остатков не проходит.`);
  $("tDev").innerHTML = A.decisions_index.map(d => `<tr class="${/отклонение/.test(d.kind) ? "dev" : ""}"><td>${d.id}<br><small class="muted">${d.kind}</small></td><td>${d.what}</td><td>${d.why}</td><td>${d.changes_conclusion}</td></tr>`).join("");
  $("rtA").innerHTML = A.redteam.filter(r => r.id.startsWith("А")).map(r => `<li>${r.title}</li>`).join("");
  $("rtB").innerHTML = A.redteam.filter(r => r.id.startsWith("Б")).map(r => `<li>${r.title}</li>`).join("");
  $("lProb").innerHTML = A.data_problems.map(p => `<li><b>${p.id}</b> ${p.title}</li>`).join("");
}).catch(showLoadError);
