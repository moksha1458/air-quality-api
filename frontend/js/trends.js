/* Trends & forecast: two-city comparison and model-vs-actual with flagged episodes. */
(function () {
  const V = window.V, $ = V.$;
  const C = { a: '#f2b880', b: '#5aa2e6' };

  const valueFor = (conc, p) => (p === 'AQI' ? V.computeAQI(conc).aqi : conc[p]);
  const stats = (arr) => { const v = arr.filter((x) => x != null); if (!v.length) return {}; const m = v.reduce((s, x) => s + x, 0) / v.length; return { mean: m, max: Math.max(...v), min: Math.min(...v) }; };
  const pearson = (x, y) => {
    const pts = x.map((v, i) => [v, y[i]]).filter(([a, b]) => a != null && b != null); if (pts.length < 3) return null;
    const mx = pts.reduce((s, p) => s + p[0], 0) / pts.length, my = pts.reduce((s, p) => s + p[1], 0) / pts.length;
    let n = 0, dx = 0, dy = 0; pts.forEach(([a, b]) => { n += (a - mx) * (b - my); dx += (a - mx) ** 2; dy += (b - my) ** 2; });
    return dx && dy ? n / Math.sqrt(dx * dy) : null;
  };

  async function compare() {
    const A = $('#trA').value, B = $('#trB').value, p = $('#trP').value, before = $('#trWin').value === '30' ? 30 : 7, today = V.today();
    if (A === B) return V.toast('Pick two different cities', true);
    $('#trSummary').innerHTML = '<span class="spin"></span> running model snapshot…';
    try {
      const [snap, la, lb] = await Promise.all([
        V.backend.snapshot(today, before, 7),
        V.live.at(...V.COORDS[A], { past: before, future: 7 }).catch(() => null),
        V.live.at(...V.COORDS[B], { past: before, future: 7 }).catch(() => null),
      ]);
      const dates = snap.dates;
      const model = (c) => dates.map((_, i) => valueFor(Object.fromEntries(V.POLL.map((q) => [q, snap.cities[c][q][i]])), p));
      const live = (l) => { const by = Object.fromEntries((l?.daily || []).map((d) => [d.date, d])); return dates.map((d) => (by[d] ? valueFor(by[d], p) : null)); };
      const mA = model(A), mB = model(B), lA = live(la), lB = live(lb);
      V.chart('trCompare', {
        type: 'line',
        data: { labels: dates.map((d) => V.shortDate(d) + (d === today ? ' •' : '')), datasets: [
          { label: `${A} · model`, data: mA, borderColor: C.a, backgroundColor: C.a, tension: 0.35, pointRadius: 2 },
          { label: `${B} · model`, data: mB, borderColor: C.b, backgroundColor: C.b, tension: 0.35, pointRadius: 2 },
          { label: `${A} · live`, hidden: !la, data: lA, borderColor: C.a, borderDash: [5, 4], pointRadius: 0, tension: 0.35 },
          { label: `${B} · live`, hidden: !lb, data: lB, borderColor: C.b, borderDash: [5, 4], pointRadius: 0, tension: 0.35 },
          { type: 'bar', label: `Gap ${A} − ${B} (model)`, data: mA.map((v, i) => (v != null && mB[i] != null ? v - mB[i] : null)), backgroundColor: mA.map((v, i) => (v - mB[i] >= 0 ? 'rgba(242,184,128,.25)' : 'rgba(90,162,230,.25)')), yAxisID: 'y' },
        ] },
      });
      const sa = stats(mA), sb = stats(mB), worse = mA.filter((v, i) => v != null && mB[i] != null && v > mB[i]).length;
      const unit = p === 'AQI' ? '' : ' µg/m³';
      $('#trSummary').textContent = `${dates[0]} → ${dates[dates.length - 1]}`;
      $('#trStats').innerHTML = [
        [`${A} mean`, V.fmt(sa.mean) + unit], [`${B} mean`, V.fmt(sb.mean) + unit], [`${A} peak`, V.fmt(sa.max) + unit], [`${B} peak`, V.fmt(sb.max) + unit],
        [`Days ${A} worse`, `${worse}/${dates.length}`], ['Trend correlation', V.fmt(pearson(mA, mB), 2)],
        [`${A} model vs live r`, V.fmt(pearson(mA, lA), 2)], [`${B} model vs live r`, V.fmt(pearson(mB, lB), 2)],
      ].map(([k, v]) => `<div class="stat">${k}<b>${v}</b></div>`).join('');
    } catch (e) { $('#trSummary').textContent = e.message; }
  }

  async function modelVsActual() {
    const city = $('#mvCity').value, p = $('#mvP').value, src = $('#mvSrc').value, end = $('#mvEnd').value || V.today();
    const days = 30, start = V.addDays(end, -(days - 1)), thr = V.THRESH[p];
    $('#mvNote').innerHTML = '<span class="spin"></span> loading…';
    try {
      let rows;
      if (src === 'dataset') {
        const dates = Array.from({ length: days }, (_, i) => V.addDays(start, i));
        const res = await V.pool(dates.map((d) => () => V.backend.preview(city, d, p)), 4);
        rows = dates.map((d, i) => {
          const r = res[i]; if (!r || r.error) return { date: d, model: null, actual: null };
          const e = r.episode_detection || {};
          return { date: d, model: r.predicted_amount, actual: e.status === 'checked' ? e.actual_amount : null, episode: e.possible_pollution_episode, anomaly: e.anomaly_flag };
        });
      } else {
        const [snap, live] = await Promise.all([V.backend.snapshot(end, days - 1, 0), V.live.range(...V.COORDS[city], start, end)]);
        const by = Object.fromEntries(live.daily.map((d) => [d.date, d[p]]));
        rows = snap.dates.map((d, i) => {
          const m = snap.cities[city][p][i], a = by[d] ?? null, diff = m != null && a != null ? a - m : null;
          return { date: d, model: m, actual: a, episode: diff != null ? diff > thr : null, anomaly: diff != null ? Math.abs(diff) > thr : null };
        });
      }
      const flagged = rows.filter((r) => r.anomaly);
      V.chart('mvChart', {
        type: 'line',
        data: { labels: rows.map((r) => V.shortDate(r.date)), datasets: [
          { label: 'Model + threshold', data: rows.map((r) => (r.model != null ? r.model + thr : null)), borderColor: 'transparent', backgroundColor: 'rgba(90,162,230,.10)', fill: '+1', pointRadius: 0 },
          { label: 'Model − threshold', data: rows.map((r) => (r.model != null ? Math.max(0, r.model - thr) : null)), borderColor: 'transparent', pointRadius: 0, fill: false },
          { label: 'Vayura model', data: rows.map((r) => r.model), borderColor: '#f2b880', tension: 0.3, pointRadius: 2 },
          { label: src === 'dataset' ? 'Actual (your dataset)' : 'Actual (live readings)', data: rows.map((r) => r.actual), borderColor: '#5aa2e6', tension: 0.3, pointRadius: 2 },
          { type: 'scatter', label: 'Flagged episode / anomaly', data: rows.map((r) => (r.anomaly ? r.actual : null)), pointStyle: 'triangle', pointRadius: 9, backgroundColor: rows.map((r) => (r.episode ? '#e0433b' : '#f2c230')), borderColor: '#fff' },
        ] },
        options: { plugins: { legend: { labels: { color: '#dfe8f5', filter: (i) => !i.text.includes('− threshold') } } } },
      });
      const have = rows.filter((r) => r.actual != null).length, eps = rows.filter((r) => r.episode).length, lows = flagged.length - eps;
      const diffs = rows.filter((r) => r.actual != null && r.model != null).map((r) => Math.abs(r.actual - r.model));
      const mae = diffs.length ? diffs.reduce((x, y) => x + y, 0) / diffs.length : null;
      const worst = rows.filter((r) => r.episode).sort((x, y) => (y.actual - y.model) - (x.actual - x.model))[0];
      $('#mvStats').innerHTML = [
        ['Days compared', have, ''], ['🔴 Pollution episodes', eps, eps ? 'hot' : ''], ['🟡 Unusually low', lows, lows ? 'warn' : ''],
        ['Mean abs. error', mae == null ? '—' : V.fmt(mae, 1) + ' µg/m³', ''], ['Worst episode', worst ? `${V.shortDate(worst.date)} (+${V.fmt(worst.actual - worst.model, 1)})` : '—', worst ? 'hot' : ''],
      ].map(([k, v, c]) => `<div class="stat ${c}">${k}<b>${v}</b></div>`).join('');
      $('#mvNote').textContent = `${flagged.length} flagged of ${have} days with actuals · threshold ±${V.fmt(thr, 2)} µg/m³ (from your model)` + (have ? '' : ' · no actuals in this range — try the other source or an earlier end date');
      $('#mvTable tbody').innerHTML = rows.slice().reverse().map((r) => {
        const d = r.model != null && r.actual != null ? r.actual - r.model : null;
        const flag = r.episode ? '🔴 Pollution episode' : r.anomaly ? '🟡 Unusually low' : r.actual == null ? '—' : '🟢 Normal';
        return `<tr class="${r.anomaly ? 'flag' : ''}${r.anomaly && !r.episode ? ' low' : ''}"><td>${r.date}</td><td>${V.fmt(r.model, 2)}</td><td>${V.fmt(r.actual, 2)}</td><td>${d == null ? '—' : (d > 0 ? '+' : '') + V.fmt(d, 2)}</td><td>${flag}</td></tr>`;
      }).join('');
    } catch (e) { $('#mvNote').textContent = e.message; }
  }
  async function syncEnd(quiet) {
    if ($('#mvSrc').value !== 'dataset') { $('#mvEnd').value = V.today(); return; }
    try { const c = await V.api('/forecast/coverage', { params: { city: $('#mvCity').value, pollutant: $('#mvP').value } }); $('#mvEnd').value = c.last_observation; if (!quiet) V.toast(`Dataset actuals run to ${c.last_observation}`); }
    catch (e) { V.toast(e.message, true); }
  }
  $('#mvSrc').addEventListener('change', () => syncEnd());
  $('#mvCity').addEventListener('change', () => syncEnd(true));

  $('#trRun').addEventListener('click', compare);
  $('#mvRun').addEventListener('click', modelVsActual);
  let shown = false;
  V.on('tabShown', (t) => { if (t === 'trends' && !shown) { shown = true; compare(); syncEnd(true).then(modelVsActual); } });
})();
