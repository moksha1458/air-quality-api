/* Govt planner: scores every land cell of India from the model's predictions (distance-weighted from the 50 model cities). */
(function () {
  const V = window.V, $ = V.$;
  let gmap, cells, marks;
  // simplified mainland India outline (lon, lat) used only to keep grid cells on land
  const INDIA = [[68.2,23.7],[68.8,22.3],[70.5,20.8],[72.6,21.3],[72.8,19],[73.4,16],[74.5,13],[75.8,10.5],[76.6,8.6],[77.5,8.1],[78.2,8.9],[79.3,10.3],[79.9,12],[80.3,13.5],[80.1,15.5],[81.3,16.3],[82.4,17],[84,18.3],[85.5,19.7],[86.9,20.8],[87,21.6],[88.6,21.6],[89,22.1],[88.7,24.2],[88.1,24.6],[88.4,26],[89.8,26],[90.4,26.2],[92,25.1],[92.3,23.7],[92.7,22],[93.2,22.3],[94.2,23.8],[94.6,25.2],[95.3,26.5],[96.2,27.3],[97.3,28.2],[96,29.4],[94.6,29.3],[93,28],[91.7,27.8],[89.6,26.8],[88.8,27.3],[88.1,27.9],[88,26.4],[86,26.6],[84,27.4],[83.3,27.3],[81,28.6],[80,28.9],[80.3,30],[79,31.2],[78.7,31.9],[78.9,32.8],[79.5,32.7],[79.3,34],[78,35.5],[76.8,35.6],[75.5,36.4],[74,36.8],[73.8,34.5],[74.6,33.8],[74.9,32.5],[74.6,31],[73.9,30.4],[73,29.6],[71.9,27.9],[70.6,28],[69.6,27],[70.2,25.7],[71,24.4],[69.1,24.3],[68.2,23.7]];
  const inside = (lon, lat) => { let c = false; for (let i = 0, j = INDIA.length - 1; i < INDIA.length; j = i++) { const [xi, yi] = INDIA[i], [xj, yj] = INDIA[j]; if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) c = !c; } return c; };
  const REG = { india: [8, 37, 68, 97.5, 1.25], north: [26, 37, 72, 81, 0.6], south: [8, 20.5, 72.5, 81, 0.6], east: [19.5, 29.5, 82, 97.5, 0.7], west: [18, 27.5, 68, 82.5, 0.7] };
  const USE = {
    wildlife: { title: 'Wildlife settlement suitability', method: 'Score rises with clean air: low PM2.5 and PM10, low NO₂ and SO₂, and low ozone (which damages vegetation). Pollutant values at each cell are your model\'s predictions for today, spread from the 50 model cities by inverse-distance weighting.', f: (c) => 100 - clamp(c['PM2.5'] / 1.2 + c.PM10 / 4 + c.NO2 * 1.2 + c.SO2 + Math.max(0, c.O3 - 60) / 2, 0, 100) },
    transport: { title: 'Transportation corridor suitability', method: 'High where the model predicts headroom for traffic gases (low NO₂ and CO) and particles. Low scores mark corridors that need clean transit (metro, e-buses) before new roads.', f: (c) => clamp(110 - c.NO2 * 2.4 - c.CO / 22 - c['PM2.5'] / 2.5, 0, 100) },
    business: { title: 'Business / industry park suitability', method: 'Favours a clean baseline (low model AQI) so new emissions stay within limits, with penalties where the model already predicts raised SO₂ or PM10.', f: (c, w, aqi) => clamp(110 - aqi / 2.6 - c.SO2 * 1.5 - c.PM10 / 6, 0, 100) },
    solar: { title: 'Solar panel suitability', method: 'Clear-sky sunshine for this latitude and date (astronomical formula, no outside data), reduced where the model predicts particulate haze (PM2.5/PM10) that dims and soils panels.', f: (c, w) => clamp(w.rad * 3.2 - c['PM2.5'] / 2.2 - c.PM10 / 7, 0, 100) },
  };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const ramp = (s) => { const t = s / 100; const C = [[181, 41, 79], [242, 194, 48], [63, 191, 127]]; const [a, b, u] = t < 0.5 ? [C[0], C[1], t * 2] : [C[1], C[2], (t - 0.5) * 2]; return `rgb(${a.map((x, i) => Math.round(x + (b[i] - x) * u)).join(',')})`; };

  /** Daily clear-sky solar energy (MJ/m²) at a latitude for today: FAO-56 extraterrestrial radiation × 0.75. */
  function clearSky(lat) {
    const doy = Math.floor((Date.now() - Date.UTC(new Date().getFullYear(), 0, 0)) / 864e5), phi = (lat * Math.PI) / 180;
    const dr = 1 + 0.033 * Math.cos((2 * Math.PI * doy) / 365), dec = 0.409 * Math.sin((2 * Math.PI * doy) / 365 - 1.39);
    const ws = Math.acos(Math.max(-1, Math.min(1, -Math.tan(phi) * Math.tan(dec))));
    const ra = ((24 * 60) / Math.PI) * 0.082 * dr * (ws * Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.sin(ws));
    return 0.75 * ra;
  }

  async function run() {
    const use = $('#gvUse').value, [la0, la1, lo0, lo1, st] = REG[$('#gvRegion').value], U = USE[use];
    $('#gvStamp').innerHTML = '<span class="spin"></span> scoring the grid with your model…'; $('#gvTitle').textContent = U.title; $('#gvMethod').textContent = U.method;
    const pts = []; for (let a = la0; a <= la1; a += st) for (let o = lo0; o <= lo1; o += st) if (inside(o + st / 2, a + st / 2)) pts.push([+(a + st / 2).toFixed(3), +(o + st / 2).toFixed(3)]);
    try {
      const day = await V.modelDay(V.today()), wx = pts.map((p) => ({ rad: clearSky(p[0]) }));
      const air = pts.map((p) => V.modelAt(day, p[0], p[1]));
      cells.clearLayers(); marks.clearLayers();
      const scored = pts.map((p, i) => ({ p, s: Math.round(U.f(air[i].conc, wx[i], air[i].aqi.aqi || 0)), aqi: air[i].aqi.aqi, wx: wx[i], c: air[i].conc }));
      const lo = Math.min(...scored.map((x) => x.s)), hi = Math.max(...scored.map((x) => x.s));
      scored.forEach((x) => (x.rel = hi > lo ? ((x.s - lo) / (hi - lo)) * 100 : 50));
      scored.forEach((x) => L.rectangle([[x.p[0] - st / 2, x.p[1] - st / 2], [x.p[0] + st / 2, x.p[1] + st / 2]], { weight: 0, fillColor: ramp(x.rel), fillOpacity: 0.5 })
        .bindTooltip(`Score <b>${x.s}</b><br>Model AQI ${x.aqi} · PM2.5 ${V.fmt(x.c['PM2.5'])} · NO₂ ${V.fmt(x.c.NO2)}<br>Clear-sky sun ${V.fmt(x.wx.rad)} MJ/m²/day`).addTo(cells));
      Object.entries(day).forEach(([c, r]) => { if (!V.COORDS[c]) return; const a = r.aqi.aqi; L.circleMarker(V.COORDS[c], { radius: 5, color: '#fff', weight: 1, fillColor: V.aqiColor(a), fillOpacity: 1 }).bindTooltip(`${c} · model AQI today ${a ?? '—'}`).addTo(marks); });
      gmap.fitBounds([[la0, lo0], [la1, lo1]]);
      const top = scored.slice().sort((a, b) => b.s - a.s).slice(0, 8);
      $('#gvTop').innerHTML = top.map((t, i) => `<li data-i="${i}">${t.p[0].toFixed(2)}, ${t.p[1].toFixed(2)} <span class="sim">score ${t.s}</span><div class="small muted" id="gvName${i}">${V.nearestCity(...t.p).city} region</div></li>`).join('');
      $('#gvTop').onclick = (e) => { const li = e.target.closest('li'); if (li) gmap.flyTo(top[+li.dataset.i].p, 8); };
      for (let i = 0; i < 4; i++) { const n = await V.reverse(...top[i].p); if (n) $('#gvName' + i).textContent = n; await V.sleep(1100); } // Nominatim: 1 request/second
      $('#gvStamp').textContent = `${pts.length} cells from your model · ${new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}`;
    } catch (e) { $('#gvStamp').textContent = e.message; }
  }

  function init() {
    if (gmap) { setTimeout(() => gmap.invalidateSize(), 50); return; }
    gmap = L.map('gmap').setView([22.5, 80], 5);
    V.baseLayer(gmap);
    cells = L.layerGroup().addTo(gmap); marks = L.layerGroup().addTo(gmap);
    $('#gvLegend').innerHTML = [0, 25, 50, 75, 100].map((s) => `<span><i style="background:${ramp(s)}"></i>${s}</span>`).join('') + '<span class="muted">← least · suitability within region · most → (absolute score in tooltip)</span><span><i style="background:#fff;border-radius:50%"></i>model AQI (city)</span>';
    run();
  }
  $('#gvRun').addEventListener('click', run);
  V.on('tabShown', (t) => t === 'govt' && init());
})();
