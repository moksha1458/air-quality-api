/* Map & Pollution DNA: every value is the Vayura model prediction (GET /snapshot), interpolated to the clicked point. */
(function () {
  const V = window.V, $ = V.$;
  let map, layer, clickMarker, modelDay = null, norm = null, metric = 'AQI', lastClick = null;
  const AXES = V.POLL;

  /* ---------- normalization + similarity (all in the browser) ---------- */
  function buildNorm(profiles) {
    const n = {}; AXES.forEach((p) => { const v = profiles.map((x) => x[p]).filter((x) => x != null); n[p] = v.length ? [Math.min(...v), Math.max(...v)] : [0, 1]; });
    return n;
  }
  const vec = (conc) => AXES.map((p) => { const [lo, hi] = norm?.[p] || [0, 1]; const v = conc?.[p]; return v == null ? 0 : Math.max(0, Math.min(1, (v - lo) / ((hi - lo) || 1))); });
  const cosine = (a, b) => { let d = 0, x = 0, y = 0; a.forEach((v, i) => { d += v * b[i]; x += v * v; y += b[i] * b[i]; }); return x && y ? d / Math.sqrt(x * y) : 0; };
  const code = (v) => 'VA-' + v.map((x) => Math.round(x * 15).toString(16)).join('').toUpperCase();

  /** Fingerprint: petals = levels, contour harmonics = pattern, colour = dominant, rings = AQI band, spin = severity. */
  V.dna = function (svg, conc, { small = false } = {}) {
    const v = vec(conc), a = V.computeAQI(conc), dom = a.dominant || 'PM2.5', col = V.POLL_INFO[dom].color, cc = a.cat?.color || '#5aa2e6';
    const id = 'd' + Math.random().toString(36).slice(2, 8), N = AXES.length;
    const pts = []; for (let k = 0; k <= 180; k++) {
      const t = (k / 180) * Math.PI * 2; let r = 52;
      v.forEach((x, i) => (r += x * 14 * Math.cos((i + 2) * t + i * 1.3)));
      pts.push([r * Math.cos(t), r * Math.sin(t)]);
    }
    const contour = 'M' + pts.map((p) => p.map((n) => n.toFixed(1)).join(' ')).join('L') + 'Z';
    const petals = v.map((x, i) => {
      const ang = (i / N) * Math.PI * 2 - Math.PI / 2, L = 22 + x * 74, w = 0.32;
      const p = (r, d) => [r * Math.cos(ang + d), r * Math.sin(ang + d)].map((n) => n.toFixed(1)).join(' ');
      return `<path d="M0 0 Q${p(L * 0.6, -w)} ${p(L, 0)} Q${p(L * 0.6, w)} 0 0Z" fill="${V.POLL_INFO[AXES[i]].color}" fill-opacity="${0.35 + x * 0.55}" stroke="${V.POLL_INFO[AXES[i]].color}" stroke-width="1"/>`;
    }).join('');
    const bands = V.CATS.indexOf(a.cat) + 1;
    const rings = Array.from({ length: Math.max(1, bands) }, (_, i) => `<circle r="${92 - i * 7}" fill="none" stroke="${cc}" stroke-opacity="${0.5 - i * 0.06}" stroke-dasharray="${2 + i * 2} ${4 + i}"/>`).join('');
    const spin = Math.max(6, 40 - (a.aqi || 0) / 12);
    const labels = small ? '' : AXES.map((p, i) => { const ang = (i / N) * Math.PI * 2 - Math.PI / 2; return `<text x="${(104 * Math.cos(ang)).toFixed(1)}" y="${(104 * Math.sin(ang) + 3).toFixed(1)}" text-anchor="middle" font-size="8" fill="#a9bfdc">${V.POLL_INFO[p].label}</text>`; }).join('');
    svg.innerHTML = `<defs><radialGradient id="${id}"><stop offset="0" stop-color="${col}" stop-opacity=".9"/><stop offset="1" stop-color="${cc}" stop-opacity=".15"/></radialGradient></defs>
      <g><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="${spin}s" repeatCount="indefinite"/>${rings}
        <path d="${contour}" fill="url(#${id})" stroke="${col}" stroke-width="1.4"><animateTransform attributeName="transform" type="scale" values="1;${1 + Math.min(0.08, (a.aqi || 0) / 3000)};1" dur="${(spin / 6).toFixed(1)}s" repeatCount="indefinite"/></path></g>
      <g>${petals}</g><circle r="9" fill="${cc}"/><text y="3" text-anchor="middle" font-size="${small ? 9 : 7}" font-weight="700" fill="#10213b">${a.aqi ?? ''}</text>${labels}`;
    return { vector: v, code: code(v), aqi: a };
  };

  function legend(el) {
    el.innerHTML = V.CATS.map((c, i) => `<span><i style="background:${c.color}"></i>${c.name} ${[0, 51, 101, 201, 301, 401][i]}+</span>`).join('') + '<span class="muted">· colours = Vayura model prediction for today</span>';
  }
  const valueOf = (r) => (metric === 'AQI' ? r.aqi.aqi : V.subIndex(metric, r.conc[metric]));

  async function loadModel() {
    try {
      modelDay = await V.modelDay(V.today());
      norm = buildNorm(Object.values(modelDay).map((r) => r.conc));
      drawLayer(); gallery();
    } catch (e) { V.toast('Model predictions unavailable: ' + e.message, true); }
  }
  function drawLayer() {
    if (!modelDay) return; layer.clearLayers();
    Object.entries(modelDay).forEach(([c, r]) => {
      if (!V.COORDS[c]) return;
      const val = valueOf(r);
      L.circleMarker(V.COORDS[c], { radius: 9, color: '#fff', weight: 1, fillColor: V.aqiColor(val), fillOpacity: 0.9 })
        .bindTooltip(`<b>${c}</b><br>Model ${metric === 'AQI' ? 'AQI' : metric + ' sub-index'}: ${val ?? '—'}${metric !== 'AQI' ? `<br>${V.fmt(r.conc[metric])} µg/m³` : ''}`)
        .on('click', () => inspect(V.COORDS[c][0], V.COORDS[c][1], c)).addTo(layer);
    });
  }
  function gallery() {
    const g = $('#dnaGallery'); g.innerHTML = '';
    Object.entries(modelDay).sort((a, b) => (a[1].aqi.aqi || 0) - (b[1].aqi.aqi || 0)).forEach(([c, r]) => {
      const t = document.createElement('div'); t.className = 'dna-tile';
      t.innerHTML = `<svg viewBox="-110 -110 220 220"></svg><b>${c}</b><div class="muted">model AQI ${r.aqi.aqi ?? '—'}</div>`;
      V.dna(t.querySelector('svg'), r.conc, { small: true });
      t.onclick = () => { map.flyTo(V.COORDS[c], 9); inspect(V.COORDS[c][0], V.COORDS[c][1], c); window.scrollTo({ top: 0, behavior: 'smooth' }); };
      g.appendChild(t);
    });
  }

  async function inspect(lat, lon, knownName) {
    lastClick = { lat, lon, knownName };
    if (clickMarker) clickMarker.remove();
    clickMarker = L.circleMarker([lat, lon], { radius: 12, color: '#f2a15c', weight: 3, fillOpacity: 0.2 }).addTo(map);
    $('#dnaTitle').innerHTML = '<span class="spin"></span> Predicting with your model…';
    const near = V.nearestCity(lat, lon), today = V.today();
    let modelError = null;
    const [day, series, name] = await Promise.all([
      modelDay ? Promise.resolve(modelDay) : V.modelDay(today).catch((e) => { modelError = e.message; return null; }),
      V.modelSeriesAt(lat, lon, today).catch((e) => { modelError = e.message; return null; }),
      knownName ? Promise.resolve(knownName) : V.reverse(lat, lon),
    ]);
    if (day && !modelDay) { modelDay = day; norm = buildNorm(Object.values(day).map((r) => r.conc)); drawLayer(); gallery(); }
    const place = name || `${lat.toFixed(3)}, ${lon.toFixed(3)}`;
    // a model city itself uses its own prediction; any other point is interpolated from all model cities
    const m = day && (knownName && day[knownName] ? day[knownName] : V.modelAt(day, lat, lon));
    if (!m || m.aqi.aqi == null) {
      $('#dnaTitle').textContent = place;
      $('#dnaStats').innerHTML = `<span class="k">Model</span><span class="muted">unavailable — ${V.esc(modelError || 'no prediction')} <a href="#" id="dnaRetry">Retry</a></span>`;
      $('#dnaRetry').onclick = (e) => { e.preventDefault(); V.clearCache(); modelDay = null; inspect(lat, lon, knownName); };
      return;
    }
    const a = m.aqi;
    clickMarker.setStyle({ fillColor: a.cat.color, fillOpacity: 0.9, color: '#fff' });
    clickMarker.bindPopup(`<b>${V.esc(place)}</b><br><span style="color:${V.tc(a.cat.color)}">● Model AQI ${a.aqi} · ${a.cat.name}</span><br>
      Dominant ${a.dominant} · nearest model city ${near.city} (${Math.round(near.km)} km)<br>
      ${V.POLL.map((p) => `${V.POLL_INFO[p].label}: ${V.fmt(m.conc[p])}`).join(' · ')}`).openPopup();
    $('#dnaTitle').textContent = place;
    const fp = V.dna($('#dnaSvg'), m.conc);
    $('#dnaSub').textContent = `Fingerprint ${fp.code} · model prediction for ${today} at ${lat.toFixed(3)}, ${lon.toFixed(3)}${knownName ? '' : ' (distance-weighted from the model cities)'}`;
    $('#dnaStats').innerHTML = [
      ['Model AQI', `<b style="color:${V.tc(a.cat.color)}">${a.aqi}</b> ${a.cat.name}`], ['Dominant', `${a.dominant} (sub-index ${a.subs[a.dominant]})`],
      ['Nearest model city', `${near.city} (${Math.round(near.km)} km)`],
      ...V.POLL.map((p) => [V.POLL_INFO[p].label, `${V.fmt(m.conc[p])} µg/m³ · sub-index ${a.subs[p] ?? '—'}`]),
    ].map(([k, v]) => `<span class="k">${k}</span><span>${v}</span>`).join('');
    const me = fp.vector;
    const ranked = Object.entries(day).filter(([c]) => c !== knownName).map(([c, r]) => ({ c, s: cosine(me, vec(r.conc)), aqi: r.aqi.aqi })).sort((x, y) => y.s - x.s).slice(0, 6);
    $('#dnaMatch').innerHTML = ranked.map((r) => `<li data-c="${V.esc(r.c)}">${V.esc(r.c)} <span class="aqi-chip" style="background:${V.aqiColor(r.aqi)}">${r.aqi ?? '—'}</span><span class="sim">${(r.s * 100).toFixed(1)}%</span></li>`).join('');
    forecast(place, series, knownName);
    V.backend.logQuery({ source_page: 'map', city: near.city, date: today, latitude: +lat.toFixed(5), longitude: +lon.toFixed(5), place_name: place, model_aqi: a.aqi });
  }
  $('#dnaMatch').addEventListener('click', (e) => { const li = e.target.closest('li[data-c]'); if (!li) return; const c = li.dataset.c; map.flyTo(V.COORDS[c], 9); inspect(V.COORDS[c][0], V.COORDS[c][1], c); });

  function forecast(place, series, knownName) {
    if (!series) return;
    const p = metric, today = V.today();
    if (knownName && modelDay?.[knownName]) series = null; // model city: use its own series below
    const draw = (ser) => {
      const mv = ser.map((d) => (p === 'AQI' ? d.aqi.aqi : d.conc[p]));
      const sev = (v) => (p === 'AQI' ? V.aqiColor(v) : V.aqiColor(V.subIndex(p, v)));
      $('#mapFcTitle').textContent = `Model forecast −7 to +7 days · ${place} · ${p === 'AQI' ? 'AQI' : p + ' µg/m³'}`;
      $('#mapFcNote').textContent = 'Vayura model (Render /snapshot), coloured by severity; future days are lighter.';
      V.chart('mapForecast', { type: 'bar', data: { labels: ser.map((d) => V.shortDate(d.date) + (d.date === today ? ' • today' : '')), datasets: [
        { label: 'Vayura model', data: mv, backgroundColor: ser.map((d, i) => (d.date > today ? sev(mv[i]) + 'aa' : sev(mv[i]))), borderRadius: 6 }] } });
    };
    if (series) draw(series); else V.modelSeries(knownName).then(draw).catch(() => {});
  }

  function init() {
    if (map) { setTimeout(() => map.invalidateSize(), 50); return; }
    map = L.map('map', { zoomControl: true, worldCopyJump: true }).setView([22.5, 80], 5);
    V.baseLayer(map);
    layer = L.layerGroup().addTo(map);
    map.on('click', (e) => inspect(e.latlng.lat, e.latlng.lng));
    legend($('#mapLegend')); loadModel();
  }
  $('#mapLayerSeg').addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    V.$$('#mapLayerSeg button').forEach((x) => x.classList.toggle('active', x === b)); metric = b.dataset.p; drawLayer();
    if (lastClick) inspect(lastClick.lat, lastClick.lon, lastClick.knownName);
  });
  V.on('tabShown', (t) => t === 'map' && init());
})();
