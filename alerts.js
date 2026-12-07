/* Alerts: trigger when the Render model's predicted AQI goes above the user's optimal limit, with reasons from the model.
   Also evaluates the user's MySQL alerts against model values. */
(function () {
  const V = window.V, $ = V.$;
  let timer = null;
  V.alertState = { items: [] };

  function reasons(city, m, preview, tomorrow) {
    const out = [], a = m.aqi, d = a.dominant;
    out.push(`Model predicts <b>${d}</b> at ${V.fmt(m.conc[d])} µg/m³ (sub-index ${a.subs[d]}) — ${V.POLL_INFO[d].desc}.`);
    const others = V.POLL.filter((p) => p !== d && (a.subs[p] || 0) > 100).map((p) => `${p} ${a.subs[p]}`);
    if (others.length) out.push(`Other pollutants above Satisfactory: ${others.join(', ')}.`);
    const overWho = V.POLL.filter((p) => m.conc[p] > V.POLL_INFO[p].who).map((p) => `${p} ${(m.conc[p] / V.POLL_INFO[p].who).toFixed(1)}×`);
    if (overWho.length) out.push(`Above WHO guideline: ${overWho.join(', ')}.`);
    if (preview && !preview.error) {
      if (preview.pollution_risk === 'High' || preview.pollution_risk === 'Elevated') out.push(`${d} risk is <b>${preview.pollution_risk}</b> compared with ${city}'s own history (model percentiles).`);
      if (preview.pollution_trend === 'Increasing') out.push(`${d} is rising: ${preview.daily_change > 0 ? '+' : ''}${preview.daily_change} µg/m³ vs yesterday.`);
      if (preview.episode_detection?.possible_pollution_episode) out.push('<b>Pollution episode flagged</b> by the model against your dataset.');
    }
    if (tomorrow?.aqi != null) out.push(`Tomorrow the model expects AQI ${tomorrow.aqi} (${tomorrow.cat.name})${tomorrow.aqi > a.aqi ? ' — getting worse' : tomorrow.aqi < a.aqi ? ' — improving' : ''}.`);
    return out;
  }

  async function scan() {
    const limit = +$('#alLimit').value || 100, watch = V.$$('#alCities option:checked').map((o) => o.value);
    V.store.set('watch', watch); V.store.set('limit', limit);
    $('#alStamp').innerHTML = '<span class="spin"></span> running your model…';
    try {
      const today = V.today(), day = await V.modelDay(today), tom = await V.modelDay(V.addDays(today, 1)).catch(() => ({}));
      const items = [];
      for (const c of watch) {
        const m = day[c]; if (!m || m.aqi.aqi == null || m.aqi.aqi <= limit) continue;
        const pv = await V.backend.preview(c, today, m.aqi.dominant).catch(() => null);
        items.push({ city: c, aqi: m.aqi.aqi, cat: m.aqi.cat, reasons: reasons(c, m, pv, tom[c]?.aqi), kind: 'limit' });
      }
      const user = V.store.get('user', '');
      if (user) {
        const mine = await V.backend.alerts.list(user).catch(() => V.store.get('ualerts', []).filter((a) => a.user_name === user));
        mine.filter((a) => a.is_active).forEach((a) => {
          const m = day[a.city]; if (!m) return;
          const val = a.pollutant === 'AQI' ? m.aqi.aqi : m.conc[a.pollutant];
          if (val > a.threshold) items.push({ city: a.city, aqi: m.aqi.aqi, cat: m.aqi.cat, kind: 'custom', reasons: [`Your alert “${V.esc(a.note || `${a.pollutant} > ${a.threshold}`)}”: model predicts ${a.pollutant} <b>${V.fmt(val)}</b>${a.pollutant === 'AQI' ? '' : ' µg/m³'} (limit ${a.threshold}).`] });
        });
      }
      V.alertState.items = items; render(limit);
      $('#alStamp').textContent = `Model scan ${new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })} · auto every 15 min`;
      if (items.length && window.Notification?.permission === 'granted') new Notification(`Vayura: ${items.length} air alert(s)`, { body: items.map((i) => `${i.city} AQI ${i.aqi}`).join(', ') });
      if (items.length) V.aira?.bubble(`Heads up! ${items[0].city} is predicted above your limit (AQI ${items[0].aqi}). Check Alerts.`);
    } catch (e) { $('#alStamp').textContent = 'Model unavailable: ' + e.message; }
  }

  function render(limit) {
    const items = V.alertState.items, badge = $('#alertBadge');
    badge.hidden = !items.length; badge.textContent = items.length;
    $('#alList').innerHTML = items.length ? items.map((i) => `<div class="card alert-item" style="border-color:${i.cat?.color}">
      <div><div class="big" style="color:${V.tc(i.cat?.color)}">${i.aqi ?? '—'}</div><div class="small muted">model AQI</div></div>
      <div><h3>${i.kind === 'custom' ? '🔔 ' : '⚠️ '}${V.esc(i.city)} · ${i.cat?.name}</h3>${i.reasons.map((r) => `<p>• ${r}</p>`).join('')}</div>
      <button class="btn small" data-city="${V.esc(i.city)}">Open</button></div>`).join('')
      : `<div class="card"><h3>All clear ✅</h3><p class="muted">The model predicts no watched city above AQI ${limit} today.</p></div>`;
  }
  $('#alList').addEventListener('click', (e) => { const c = e.target.dataset.city; if (c) V.emit('setCity', c); });
  $('#alScan').addEventListener('click', scan);
  $('#alNotify').addEventListener('click', async () => {
    if (!('Notification' in window)) return V.toast('Notifications not supported', true);
    const p = await Notification.requestPermission(); V.toast(p === 'granted' ? 'Notifications on' : 'Notifications blocked', p !== 'granted');
  });
  V.alerts = {
    init() {
      $('#alLimit').value = V.store.get('limit', 100);
      const w = V.store.get('watch', [V.state.city, 'Delhi', 'Mumbai'].filter((c, i, a) => a.indexOf(c) === i));
      V.fillSelect($('#alCities'), V.cities); V.$$('#alCities option').forEach((o) => (o.selected = w.includes(o.value)));
      clearInterval(timer); timer = setInterval(scan, 15 * 60 * 1000);
      setTimeout(scan, 4000);
    },
  };
})();
