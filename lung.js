/* Lung health: exposure from places the user visits, exposure-rate predictor, and user alerts stored in MySQL. */
(function () {
  const V = window.V, $ = V.$;
  let places = V.store.get('places', []);
  const W = { 'PM2.5': 0.35, PM10: 0.15, NO2: 0.2, SO2: 0.1, O3: 0.15, CO: 0.05 };
  const INDOOR = { 'PM2.5': 0.55, PM10: 0.4, NO2: 0.5, SO2: 0.4, O3: 0.3, CO: 0.9 }; // typical indoor/outdoor ratios

  function renderPlaces() {
    $('#lpList').innerHTML = places.map((p, i) => `<li><span><b>${V.esc(p.name)}</b> · ${p.hours} h/day · ${({ 0.5: 'resting', 1: 'light', 1.6: 'moderate', 3: 'heavy' })[p.br] || p.br + ' m³/h'}${p.indoor ? ' · indoors' : ''}</span><button class="btn small danger" data-i="${i}">✕</button></li>`).join('') || '<li class="muted">Add home, office, commute, gym…</li>';
    V.store.set('places', places);
  }
  $('#lpList').addEventListener('click', (e) => { if (e.target.dataset.i != null) { places.splice(+e.target.dataset.i, 1); renderPlaces(); } });
  $('#lpAdd').addEventListener('click', async () => {
    const name = $('#lpName').value.trim(); if (!name) return;
    const g = await V.geocode(name).catch(() => null); if (!g) return V.toast('Place not found', true);
    places.push({ name: `${g.name}${g.admin1 ? ', ' + g.admin1 : ''}`, lat: g.latitude, lon: g.longitude, hours: +$('#lpHours').value || 1, br: +$('#lpAct').value, indoor: $('#lpIndoor').checked });
    $('#lpName').value = ''; renderPlaces();
  });

  function lungSVG(score, load) {
    const c = score >= 80 ? '#3fbf7f' : score >= 60 ? '#9ccc3c' : score >= 40 ? '#f2c230' : score >= 20 ? '#f08a24' : '#e0433b';
    const dots = Array.from({ length: Math.min(80, Math.round(load * 6)) }, () => { const left = Math.random() < 0.5, x = left ? 45 + Math.random() * 40 : 115 + Math.random() * 40, y = 50 + Math.random() * 100; return `<circle cx="${x.toFixed(0)}" cy="${y.toFixed(0)}" r="${(1 + Math.random() * 1.8).toFixed(1)}" fill="#3a2f28" opacity=".55"/>`; }).join('');
    $('#lungSvg').innerHTML = `<g><animateTransform attributeName="transform" type="scale" values="1;1.035;1" dur="4s" repeatCount="indefinite" additive="sum"/>
      <path d="M100 18 V70 M100 70 Q88 78 80 92 M100 70 Q112 78 120 92" stroke="#f5efe4" stroke-width="5" fill="none" stroke-linecap="round"/>
      <path d="M86 60 C60 50 34 80 34 120 C34 150 52 166 74 160 C88 156 92 140 92 120 L92 80 Z" fill="${c}" opacity=".85"/>
      <path d="M114 60 C140 50 166 80 166 120 C166 150 148 166 126 160 C112 156 108 140 108 120 L108 80 Z" fill="${c}" opacity=".85"/>${dots}</g>`;
  }

  async function calc() {
    if (!places.length) return V.toast('Add at least one place', true);
    $('#lungScore').innerHTML = '<span class="spin"></span>';
    try {
      // Model predictions for today at each place (inverse-distance from the model's city predictions)
      const day = await V.modelDay(V.today()), snap = await V.backend.snapshot(V.today(), 7, 7);
      let total = places.reduce((s, p) => s + p.hours, 0);
      const segs = places.map((p) => ({ ...p, air: { current: V.modelAt(day, p.lat, p.lon).conc }, near: V.nearestCity(p.lat, p.lon) }));
      if (total < 24) segs.push({ ...segs[0], name: segs[0].name + ' (rest of day, resting indoors)', hours: 24 - total, br: 0.5, indoor: true }); // remainder at first place
      total = Math.max(24, total);
      const eff = (s, p, conc) => (conc ?? 0) * (s.indoor ? INDOOR[p] : 1);
      const tw = {}, dose = {}, week = {};
      V.POLL.forEach((p) => {
        tw[p] = segs.reduce((a, s) => a + eff(s, p, s.air.current[p]) * s.hours, 0) / total;
        dose[p] = segs.reduce((a, s) => a + eff(s, p, s.air.current[p]) * s.hours * s.br, 0);
        // model projection: average next-7-day predicted level for each place's nearest model city
        week[p] = snap ? segs.reduce((a, s) => { const v = (snap.cities[s.near.city]?.[p] || []).slice(snap.dates.indexOf(V.today()) + 1).filter((x) => x != null); return a + eff(s, p, v.length ? v.reduce((x, y) => x + y, 0) / v.length : s.air.current[p]) * s.hours; }, 0) / total : null;
      });
      const vent = segs.reduce((a, s) => a + s.br * s.hours, 0) / total / 0.75;
      const E = V.POLL.reduce((a, p) => a + W[p] * (tw[p] / V.POLL_INFO[p].who), 0);
      const score = Math.round(100 * Math.exp(-0.5 * Math.max(0, E * vent - 0.3)));
      const Ew = snap ? V.POLL.reduce((a, p) => a + W[p] * (week[p] / V.POLL_INFO[p].who), 0) : null;
      const scoreW = Ew != null ? Math.round(100 * Math.exp(-0.5 * Math.max(0, Ew * vent - 0.3))) : null;
      const label = score >= 80 ? 'Healthy exposure' : score >= 60 ? 'Mild lung stress' : score >= 40 ? 'Moderate lung stress' : score >= 20 ? 'High lung stress' : 'Severe lung stress';
      $('#lungScore').textContent = score; $('#lungScore').style.color = score >= 60 ? '#9ccc3c' : score >= 40 ? '#f2c230' : '#e0433b';
      $('#lungLabel').textContent = label; lungSVG(score, E * vent);
      const cig = tw['PM2.5'] / 22;
      $('#lungDetail').innerHTML = [
        ['24-h weighted PM2.5', `${V.fmt(tw['PM2.5'])} µg/m³ (${V.fmt(tw['PM2.5'] / 15, 1)}× WHO)`],
        ['Cigarette equivalent', `≈ ${V.fmt(cig, 1)} per day · ${V.fmt(cig * 7, 0)} per week`],
        ['Inhaled PM2.5 today', `${V.fmt(dose['PM2.5'] / 1000, 2)} mg`], ['Inhaled NO₂ today', `${V.fmt(dose.NO2 / 1000, 2)} mg`],
        ['Breathing load', `${V.fmt(vent, 2)}× resting average`],
        ['Next 7 days (model)', scoreW != null ? `projected score ${scoreW} ${scoreW < score ? '↓ worse' : scoreW > score ? '↑ better' : ''}` : '—'],
        ['Biggest contributor', segs.slice().sort((a, b) => eff(b, 'PM2.5', b.air.current['PM2.5']) * b.hours * b.br - eff(a, 'PM2.5', a.air.current['PM2.5']) * a.hours * a.br)[0].name],
        ['Source', 'Vayura model predictions (Render), interpolated to your places'],
        ['Note', 'Exposure indicator from air levels, time and breathing rate; not a medical diagnosis.'],
      ].map(([k, v]) => `<span class="k">${k}</span><span>${V.esc(v)}</span>`).join('');
      V.aira?.bubble(`Your lung score is ${score}. Ask me how to lower your exposure!`);
    } catch (e) { $('#lungScore').textContent = '—'; V.toast(e.message, true); }
  }

  /* ---------- exposure-rate predictor ---------- */
  function exInputs() { $('#exConc').innerHTML = V.POLL.map((p) => `<label>${V.POLL_INFO[p].label} µg/m³<input data-p="${p}" type="number" min="0" step="0.1" placeholder="model"></label>`).join(''); }
  async function exRun() {
    const city = $('#exCity').value, h = +$('#exHours').value || 1, br = +$('#exAct').value, out = $('#exOut');
    out.innerHTML = '<span class="spin"></span> fetching model predictions for blanks…';
    try {
      const model = await V.backend.previewAll(city, V.today());
      const rows = V.POLL.map((p) => {
        const inp = V.$(`#exConc input[data-p="${p}"]`).value, c = inp !== '' ? +inp : model[p]?.predicted_amount;
        const d = (c ?? 0) * br * h, rate = (c ?? 0) * br, ref = V.POLL_INFO[p].who * 0.75 * h, ratio = ref ? d / ref : null;
        return { p, c, src: inp !== '' ? 'you' : 'model', d, rate, ratio };
      });
      const pm = rows[0], cig = ((pm.c ?? 0) * h) / 24 / 22;
      out.innerHTML = `<div class="table-wrap"><table class="tbl"><thead><tr><th>Pollutant</th><th>Conc.</th><th>Rate (µg/h)</th><th>Dose (µg)</th><th>vs WHO-level dose</th></tr></thead><tbody>
        ${rows.map((r) => `<tr class="${r.ratio > 2 ? 'flag' : ''}"><td>${V.POLL_INFO[r.p].label}</td><td>${V.fmt(r.c)} <span class="small muted">${r.src}</span></td><td>${V.fmt(r.rate)}</td><td>${V.fmt(r.d)}</td><td>${V.fmt(r.ratio, 1)}× ${r.ratio > 2 ? '⚠️' : r.ratio > 1 ? '•' : '✓'}</td></tr>`).join('')}</tbody></table></div>
        <div class="trend-stats"><div class="stat">PM2.5 cigarette-equivalent<b>${V.fmt(cig, 2)}</b></div><div class="stat">Total particulate dose<b>${V.fmt((rows[0].d + rows[1].d) / 1000, 2)} mg</b></div>
        <div class="stat">Exposure rate (PM2.5)<b>${V.fmt(rows[0].rate)} µg/h</b></div></div>
        <p class="small muted">Rate = concentration × breathing rate (${br} m³/h). WHO-level dose = guideline concentration × 0.75 m³/h × ${h} h.</p>`;
    } catch (e) { out.textContent = e.message; }
  }

  /* ---------- user alerts (MySQL via /user-alerts) ---------- */
  let localMode = false;
  async function loadAlerts() {
    const user = $('#uaUser').value.trim(); V.store.set('user', user); if (!user) { $('#uaList').innerHTML = '<li class="muted">Enter your name to see your alerts.</li>'; return; }
    let rows;
    try { rows = await V.backend.alerts.list(user); localMode = false; }
    catch (e) { if (e.status === 404) { localMode = true; rows = V.store.get('ualerts', []).filter((a) => a.user_name === user); } else { $('#uaList').innerHTML = `<li class="muted">${V.esc(e.message)}</li>`; return; } }
    const day = await V.modelDay(V.today()).catch(() => null);
    $('#uaList').innerHTML = rows.map((a) => {
      const m = day?.[a.city], now = m ? (a.pollutant === 'AQI' ? m.aqi.aqi : m.conc[a.pollutant]) : null, hit = now != null && now > a.threshold;
      return `<li><span>${hit ? '🔴' : a.is_active ? '🟢' : '⚪'} <b>${V.esc(a.city)}</b> · ${a.pollutant} &gt; ${a.threshold}${a.note ? ' · ' + V.esc(a.note) : ''} <span class="small muted">model now ${V.fmt(now)}</span></span>
        <span><button class="btn small" data-tog="${a.alert_id}">${a.is_active ? 'Pause' : 'Resume'}</button> <button class="btn small danger" data-del="${a.alert_id}">✕</button></span></li>`;
    }).join('') + (localMode ? '<li class="small muted">Backend /user-alerts not deployed yet — saved in this browser. Deploy the updated backend to store alerts in MySQL.</li>' : '') || '<li class="muted">No alerts yet.</li>';
    $('#uaList').dataset.rows = JSON.stringify(rows);
  }
  $('#uaAdd').addEventListener('click', async () => {
    const b = { user_name: $('#uaUser').value.trim(), city: $('#uaCity').value, pollutant: $('#uaP').value, threshold: +$('#uaThr').value, note: $('#uaNote').value.trim() || null, is_active: true };
    if (!b.user_name) return V.toast('Enter your name first', true);
    try {
      if (localMode) { const all = V.store.get('ualerts', []); all.push({ ...b, alert_id: Date.now() }); V.store.set('ualerts', all); }
      else await V.backend.alerts.create(b);
      V.toast('Alert saved'); loadAlerts();
    } catch (e) { if (e.status === 404) { localMode = true; $('#uaAdd').click(); } else V.toast(e.message, true); }
  });
  $('#uaList').addEventListener('click', async (e) => {
    const rows = JSON.parse($('#uaList').dataset.rows || '[]'), id = e.target.dataset.tog || e.target.dataset.del; if (!id) return;
    const a = rows.find((r) => String(r.alert_id) === id), user = $('#uaUser').value.trim();
    try {
      if (localMode) {
        let all = V.store.get('ualerts', []);
        all = e.target.dataset.del ? all.filter((r) => String(r.alert_id) !== id) : all.map((r) => (String(r.alert_id) === id ? { ...r, is_active: !r.is_active } : r));
        V.store.set('ualerts', all);
      } else if (e.target.dataset.del) await V.backend.alerts.remove(id, user);
      else await V.backend.alerts.update(id, { user_name: user, city: a.city, pollutant: a.pollutant, threshold: a.threshold, note: a.note, is_active: !a.is_active });
      loadAlerts();
    } catch (err) { V.toast(err.message, true); }
  });
  $('#uaUser').addEventListener('change', loadAlerts);

  $('#lungRun').addEventListener('click', calc);
  $('#exRun').addEventListener('click', exRun);
  V.lung = { init() { exInputs(); renderPlaces(); $('#uaUser').value = V.store.get('user', ''); } };
  let shown = false;
  V.on('tabShown', async (t) => { if (t === 'lung' && !shown) { shown = true; loadAlerts(); } });
})();
