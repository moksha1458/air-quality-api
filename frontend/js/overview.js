/* Overview: every value comes from the Vayura model on Render (/predict/preview, /snapshot), AQI by the CPCB formula. */
(function () {
  const V = window.V, $ = V.$;

  /* ---------- animated pollutant particles (density + speed follow the model's predictions) ---------- */
  const cv = $('#particles'), ctx = cv.getContext('2d');
  let parts = [], speed = 0.4, W = 0, H = 0, running = true;
  const resize = () => { W = cv.width = innerWidth * devicePixelRatio; H = cv.height = innerHeight * devicePixelRatio; };
  addEventListener('resize', resize); resize();
  document.addEventListener('visibilitychange', () => { running = !document.hidden; if (running) requestAnimationFrame(loop); });
  const SIZE = { 'PM2.5': 2.2, PM10: 3.6, NO2: 1.6, SO2: 1.6, O3: 1.4, CO: 1.8 };
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  V.particles = {
    set(conc, aqi) {
      parts = []; speed = reduce ? 0.05 : 0.25 + Math.min(aqi || 0, 500) / 160;
      V.POLL.forEach((p) => {
        const s = V.subIndex(p, conc?.[p]) || 0, n = Math.round(6 + (s / 500) * 140);
        for (let i = 0; i < n; i++) parts.push({ p, x: Math.random() * W, y: Math.random() * H, vx: Math.random() - 0.5, vy: Math.random() - 0.5, r: SIZE[p] * devicePixelRatio * (0.7 + Math.random() * 0.8), a: 0.25 + (s / 500) * 0.6, ph: Math.random() * 6.28 });
      });
    },
  };
  function loop(t) {
    if (!running) return;
    ctx.clearRect(0, 0, W, H);
    for (const q of parts) {
      q.vx = (q.vx + (Math.random() - 0.5) * 0.08) * 0.97; q.vy = (q.vy + (Math.random() - 0.5) * 0.08 - 0.004) * 0.97;
      q.x += q.vx * speed * 3 + Math.sin(t / 2000 + q.ph) * 0.2 * speed; q.y += q.vy * speed * 3;
      if (q.x < 0) q.x += W; if (q.x > W) q.x -= W; if (q.y < 0) q.y += H; if (q.y > H) q.y -= H;
      ctx.beginPath(); ctx.fillStyle = V.POLL_INFO[q.p].color; ctx.globalAlpha = q.a * (0.75 + 0.25 * Math.sin(t / 700 + q.ph));
      ctx.arc(q.x, q.y, q.r, 0, 6.283); ctx.fill();
    }
    ctx.globalAlpha = 1; requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);

  /* ---------- overview ---------- */
  let runId = 0;
  async function run() {
    const id = ++runId;
    const city = $('#ovCity').value, date = $('#ovDate').value || V.today(), focus = $('#ovPollutant').value;
    Object.assign(V.state, { city, date, pollutant: focus }); V.store.set('city', city);
    $('#ovRun').disabled = true; $('#ovStamp').innerHTML = '<span class="spin"></span> predicting with your model…';
    const model = await V.backend.previewAll(city, date);
    if (id !== runId) return;
    $('#ovRun').disabled = false;
    const errors = V.POLL.filter((p) => model[p]?.error);
    if (errors.length === V.POLL.length) {
      $('#ovStamp').textContent = 'Model API error: ' + model[V.POLL[0]].error;
      V.toast('Could not reach your model API — check ⚙ Settings', true); return;
    }
    const conc = Object.fromEntries(V.POLL.map((p) => [p, model[p]?.predicted_amount]));
    const mAqi = V.computeAQI(conc);
    Object.assign(V.state, { model, modelAqi: mAqi });
    $('#ovStamp').textContent = `Model ${model[focus]?.forecast_version || ''} · ${new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}${errors.length ? ` · unavailable: ${errors.join(', ')}` : ''}`;

    $('#ovAqi').textContent = mAqi.aqi ?? '—';
    $('#ovCat').textContent = mAqi.cat ? `${mAqi.cat.name} · ${city}` : 'Not enough pollutants';
    $('#ovDominant').textContent = mAqi.dominant ? `${mAqi.dominant} (${mAqi.subs[mAqi.dominant]})` : '—';
    $('#ovAdvice').textContent = mAqi.cat?.advice || '';
    V.gauge($('#ovGauge'), mAqi.aqi);
    V.setSeverity(mAqi.aqi); V.particles.set(conc, mAqi.aqi);

    renderFocus(); renderCards(); await trend(city, date, focus);
    V.emit('overview', V.state);
    persist(id, city, date, mAqi);
  }

  /** Save the six predictions + the user's input to MySQL in the background (shown as a small status line). */
  let saving = '';
  async function persist(id, city, date, mAqi) {
    const key = city + date; if (saving === key) return; saving = key;
    const st = $('#ovSaved'); st.innerHTML = '<span class="spin"></span> saving to database…';
    try {
      const saved = await V.backend.saveAll(city, date);
      const ok = V.POLL.filter((p) => saved[p]?.prediction_id), fresh = ok.filter((p) => saved[p].source === 'model');
      const c = V.COORDS[city] || [];
      await Promise.all(ok.map((p) => V.backend.logQuery({
        source_page: 'overview', city, date, pollutant: p, prediction_id: saved[p].prediction_id,
        latitude: c[0], longitude: c[1], place_name: city, model_aqi: mAqi?.aqi ?? null,
      })));
      if (id === runId) st.textContent = ok.length ? `💾 Saved to database (${fresh.length} new, ${ok.length - fresh.length} already stored)` : 'Not saved: ' + (saved['PM2.5']?.error || 'database unavailable');
    } catch (e) { if (id === runId) st.textContent = 'Not saved: ' + e.message; }
    finally { saving = ''; }
  }

  function renderFocus() {
    const s = V.state, p = s.pollutant, r = s.model[p] || {};
    $('#ovFocusVal').textContent = V.fmt(r.predicted_amount, 2);
    const ep = r.episode_detection || {};
    const tag = (t, c) => `<span class="tag ${c || ''}">${V.esc(t)}</span>`;
    $('#ovFocusTags').innerHTML = r.error ? tag(r.error, 'hot') : [
      tag('Risk: ' + r.pollution_risk, r.pollution_risk === 'High' ? 'hot' : r.pollution_risk === 'Elevated' ? 'warn' : 'ok'),
      tag('Trend: ' + r.pollution_trend + (r.daily_change != null ? ` (${r.daily_change > 0 ? '+' : ''}${V.fmt(r.daily_change, 2)})` : '')),
      ep.status === 'checked' ? tag(ep.possible_pollution_episode ? 'Episode flagged' : ep.anomaly_flag ? 'Anomaly' : 'No anomaly', ep.anomaly_flag ? 'hot' : 'ok') : tag('Episode: not checked'),
      tag(`Sub-index ${V.subIndex(p, r.predicted_amount) ?? '—'}`),
    ].join('');
    $('#ovWho').innerHTML = r.predicted_amount == null ? '—' : `${V.fmt(r.predicted_amount / V.POLL_INFO[p].who, 1)}× <span class="small muted">WHO guideline (${V.POLL_INFO[p].who} µg/m³)</span>`;
    const m = (s.date || '').split('-')[1];
    $('#ovInputs').innerHTML = r.error ? '' : [
      ['Endpoint', 'POST /predict/preview'], ['city (one-hot)', `city_${s.city} = 1`], ['month', Number(m)],
      ['last_year (lag)', r.lag_source === 'actual_previous_year' ? `observed value on ${r.anchor_date}` : `observed median for ${r.anchor_month}`],
      ['Forecast method', `${r.forecast_method} · ${r.forecast_steps} step(s)`], ['Episode threshold', `${V.fmt(V.THRESH[p], 2)} µg/m³`],
    ].map(([k, v]) => `<span class="k">${k}</span><span>${V.esc(v)}</span>`).join('');
    $('#ovExplain').textContent = r.explanation || '';
  }

  function renderCards() {
    const s = V.state;
    $('#ovPollutants').innerHTML = V.POLL.map((p) => {
      const r = s.model[p] || {}, si = V.subIndex(p, r.predicted_amount);
      const arrow = r.pollution_trend === 'Increasing' ? '▲' : r.pollution_trend === 'Decreasing' ? '▼' : '●';
      return `<div class="pcard ${p === s.pollutant ? 'sel' : ''}" data-p="${p}" tabindex="0">
        <div class="pname"><span style="color:${V.tc(V.POLL_INFO[p].color)}">${V.POLL_INFO[p].label}</span><span class="small muted">${r.pollution_risk || ''}</span></div>
        <div class="pv">${V.fmt(r.predicted_amount, 1)} <small class="muted" style="font-size:.7rem">µg/m³</small></div>
        <div class="bar" title="CPCB sub-index ${si}"><i style="width:${Math.min(100, (si || 0) / 5)}%;background:${V.aqiColor(si)}"></i></div>
        <div class="small muted">Sub-index ${si ?? '—'} · ${arrow} ${r.pollution_trend || ''}</div></div>`;
    }).join('');
  }
  const pick = (c) => {
    $('#ovPollutant').value = c.dataset.p; V.state.pollutant = c.dataset.p; renderFocus(); renderCards();
    trend(V.state.city, V.state.date, c.dataset.p);
  };
  $('#ovPollutants').addEventListener('click', (e) => { const c = e.target.closest('.pcard'); if (c) pick(c); });
  $('#ovPollutants').addEventListener('keydown', (e) => { const c = e.target.closest('.pcard'); if (c && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pick(c); } });

  function outlook(snap, city, date) {
    const days = snap.dates.map((d, i) => ({ d, a: V.computeAQI(Object.fromEntries(V.POLL.map((q) => [q, snap.cities[city]?.[q]?.[i]]))) }));
    $('#ovOutlook').innerHTML = days.filter((x) => x.d >= date).map((x) => `<div class="od ${x.d === date ? 'today' : ''}" style="border-color:${x.a.cat?.color || '#6b84a6'}">${x.d === date ? 'Today' : new Date(x.d + 'T12:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric' })}<b style="color:${V.tc(x.a.cat?.color)}">${x.a.aqi ?? '—'}</b>${x.a.cat?.name || ''}<div class="muted">${x.a.dominant || ''}</div></div>`).join('');
    const t = days.find((x) => x.d === V.addDays(date, 1));
    V.state.tomorrowAqi = t?.a;
    $('#ovTomorrow').innerHTML = t?.a.aqi != null ? `<span style="color:${V.tc(t.a.cat.color)}">${t.a.aqi}</span> ${t.a.cat.name}` : '—';
    $('#ovTomorrow2').innerHTML = t?.a.aqi != null ? `AQI <span style="color:${V.tc(t.a.cat.color)}">${t.a.aqi}</span> ${t.a.cat.name} <span class="small muted">· ${V.state.pollutant} ${V.fmt(snap.cities[city]?.[V.state.pollutant]?.[snap.dates.indexOf(t.d)], 1)} µg/m³</span>` : '—';
    const ahead = days.filter((x) => x.d >= date && x.a.aqi != null);
    const peak = ahead.reduce((a, b) => (b.a.aqi > (a?.a.aqi ?? -1) ? b : a), null);
    $('#ovPeak').innerHTML = peak ? `<span style="color:${V.tc(peak.a.cat.color)}">${peak.a.aqi}</span> on ${V.shortDate(peak.d)}` : '—';
  }

  async function trend(city, date, p) {
    try {
      const snap = await V.backend.snapshot(date, 7, 7);
      outlook(snap, city, date);
      const series = snap.cities[city]?.[p] || [];
      V.chart('ovTrend', {
        type: 'line',
        data: { labels: snap.dates.map((d) => V.shortDate(d) + (d === date ? ' •' : '')), datasets: [
          { label: `Model ${p} (µg/m³)`, data: series, borderColor: '#f2a15c', backgroundColor: 'rgba(242,161,92,.18)', fill: true, tension: 0.35, pointRadius: 3,
            pointBackgroundColor: series.map((v) => V.aqiColor(V.subIndex(p, v))) },
          { label: 'Episode threshold', data: snap.dates.map(() => V.THRESH[p]), borderColor: 'rgba(224,67,59,.6)', borderWidth: 1, pointRadius: 0, borderDash: [2, 3] },
        ] },
      });
    } catch (e) { $('#ovOutlook').innerHTML = `<span class="muted small">Outlook unavailable: ${V.esc(e.message)}</span>`; }
  }

  $('#ovRun').addEventListener('click', run);
  $('#ovCity').addEventListener('change', run);
  $('#ovDate').addEventListener('change', run);
  $('#ovPollutant').addEventListener('change', () => { V.state.pollutant = $('#ovPollutant').value; if (V.state.model?.PM10) { renderFocus(); renderCards(); trend(V.state.city, V.state.date, V.state.pollutant); } });
  $('#ovLocate').addEventListener('click', () => {
    if (!navigator.geolocation) return V.toast('Location not available', true);
    navigator.geolocation.getCurrentPosition((pos) => {
      const n = V.nearestCity(pos.coords.latitude, pos.coords.longitude);
      V.toast(`Nearest model city: ${n.city} (${Math.round(n.km)} km)`); $('#ovCity').value = n.city; run();
    }, () => V.toast('Location permission denied', true));
  });
  V.on('theme', () => { if (V.state.model?.PM10) { renderFocus(); renderCards(); trend(V.state.city, V.state.date, V.state.pollutant); } });
  V.on('setCity', (c) => { $('#ovCity').value = c; V.emit('tab', 'overview'); run(); });
  V.overview = { run };
})();
