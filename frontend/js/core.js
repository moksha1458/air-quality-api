/* Vayura core: configuration, backend API, live readings, AQI formula, Gemini, shared state. */
(function () {
  const V = (window.V = {});

  /* ---------- storage (wrapped: storage can be unavailable) ---------- */
  V.store = {
    get(k, d) { try { const v = localStorage.getItem('vayura.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem('vayura.' + k, JSON.stringify(v)); } catch { /* ignore */ } },
  };

  V.cfg = {
    api: V.store.get('api', 'https://air-quality-api-x245.onrender.com'),
    key: V.store.get('key', ''),
    model: V.store.get('model', 'gemini-3.5-flash'),
  };

  /* ---------- pollutants (names match the model's pickle) ---------- */
  V.POLL = ['PM2.5', 'PM10', 'NO2', 'SO2', 'O3', 'CO'];
  V.POLL_INFO = {
    'PM2.5': { om: 'pm2_5', label: 'PM2.5', color: '#f2b880', agg: 'mean', who: 15, desc: 'fine particles from combustion, traffic, crop and waste burning' },
    'PM10': { om: 'pm10', label: 'PM10', color: '#d9a066', agg: 'mean', who: 45, desc: 'coarse dust from roads, construction and soil' },
    'NO2': { om: 'nitrogen_dioxide', label: 'NO₂', color: '#5aa2e6', agg: 'mean', who: 25, desc: 'traffic and power-plant exhaust gas' },
    'SO2': { om: 'sulphur_dioxide', label: 'SO₂', color: '#b48ee8', agg: 'mean', who: 40, desc: 'coal burning and industrial emissions' },
    'O3': { om: 'ozone', label: 'O₃', color: '#56d0c8', agg: 'max8h', who: 100, desc: 'ground-level ozone formed by sunlight acting on NOx and VOCs' },
    'CO': { om: 'carbon_monoxide', label: 'CO', color: '#e6788c', agg: 'max8h', who: 4000, desc: 'incomplete combustion from vehicles and stoves' },
  };
  // Episode thresholds from air_quality_models.pkl; replaced at runtime by /model/info when available.
  V.THRESH = { 'PM2.5': 43.9087, PM10: 78.0703, NO2: 12.5158, SO2: 11.7543, O3: 49.3049, CO: 571.5238 };

  /* ---------- the 50 cities the model knows (coordinates only, for mapping) ---------- */
  V.COORDS = {
    Agartala: [23.83, 91.28], Agra: [27.18, 78.01], Ahmedabad: [23.02, 72.57], Amritsar: [31.63, 74.87], Bengaluru: [12.97, 77.59],
    Bhopal: [23.26, 77.41], Bhubaneswar: [20.30, 85.82], Chandigarh: [30.73, 76.78], Chennai: [13.08, 80.27], Coimbatore: [11.02, 76.96],
    Dehradun: [30.32, 78.03], Delhi: [28.61, 77.21], Gangtok: [27.33, 88.61], Guwahati: [26.14, 91.74], Gwalior: [26.22, 78.18],
    Hyderabad: [17.39, 78.49], Imphal: [24.82, 93.94], Indore: [22.72, 75.86], Jaipur: [26.91, 75.79], Jammu: [32.73, 74.86],
    Jodhpur: [26.24, 73.02], Kanpur: [26.45, 80.33], Kochi: [9.93, 76.27], Kolkata: [22.57, 88.36], Leh: [34.15, 77.58],
    Lucknow: [26.85, 80.95], Ludhiana: [30.90, 75.86], Madurai: [9.93, 78.12], Mangaluru: [12.91, 74.86], Mumbai: [19.08, 72.88],
    Mysuru: [12.30, 76.64], Nagpur: [21.15, 79.09], Nashik: [20.00, 73.79], Panaji: [15.49, 73.83], Patna: [25.59, 85.14],
    'Port Blair': [11.62, 92.73], Prayagraj: [25.44, 81.85], Puducherry: [11.94, 79.81], Pune: [18.52, 73.86], Raipur: [21.25, 81.63],
    Ranchi: [23.34, 85.31], Shillong: [25.58, 91.89], Shimla: [31.10, 77.17], Srinagar: [34.08, 74.80], Surat: [21.17, 72.83],
    Thiruvananthapuram: [8.52, 76.94], Vadodara: [22.31, 73.18], Varanasi: [25.32, 82.97], Vijayawada: [16.51, 80.65], Visakhapatnam: [17.69, 83.22],
  };
  V.cities = Object.keys(V.COORDS); // replaced by GET /cities on boot

  /* ---------- AQI: CPCB National AQI breakpoints (µg/m³; CO converted to mg/m³) ---------- */
  const BP = {
    'PM2.5': [[0, 30], [30, 60], [60, 90], [90, 120], [120, 250], [250, 380]],
    PM10: [[0, 50], [50, 100], [100, 250], [250, 350], [350, 430], [430, 600]],
    NO2: [[0, 40], [40, 80], [80, 180], [180, 280], [280, 400], [400, 600]],
    SO2: [[0, 40], [40, 80], [80, 380], [380, 800], [800, 1600], [1600, 2400]],
    O3: [[0, 50], [50, 100], [100, 168], [168, 208], [208, 748], [748, 1000]],
    CO: [[0, 1], [1, 2], [2, 10], [10, 17], [17, 34], [34, 50]],
  };
  const IR = [[0, 50], [50, 100], [100, 200], [200, 300], [300, 400], [400, 500]];
  V.CATS = [
    { key: 'good', name: 'Good', max: 50, color: '#3fbf7f', mood: 'joy', advice: 'Air is clean. Great time for outdoor activity and opening windows.' },
    { key: 'satisfactory', name: 'Satisfactory', max: 100, color: '#9ccc3c', mood: 'happy', advice: 'Acceptable air. Very sensitive people should limit long, heavy exertion outdoors.' },
    { key: 'moderate', name: 'Moderate', max: 200, color: '#f2c230', mood: 'neutral', advice: 'People with asthma, heart or lung disease, children and older adults should cut down prolonged outdoor exertion.' },
    { key: 'poor', name: 'Poor', max: 300, color: '#f08a24', mood: 'worried', advice: 'Breathing discomfort for most on long exposure. Wear an N95 outdoors and move workouts indoors.' },
    { key: 'verypoor', name: 'Very Poor', max: 400, color: '#e0433b', mood: 'sad', advice: 'Respiratory illness risk on prolonged exposure. Stay indoors, run a purifier, keep windows shut.' },
    { key: 'severe', name: 'Severe', max: 1e9, color: '#b5294f', mood: 'masked', advice: 'Health emergency level. Avoid going out; even healthy people are affected. Use N95 if you must step out.' },
  ];
  V.cat = (aqi) => (aqi == null || isNaN(aqi) ? null : V.CATS.find((c) => aqi <= c.max));
  V.subIndex = (p, conc) => {
    if (conc == null || isNaN(conc) || conc < 0) return null;
    const c = p === 'CO' ? conc / 1000 : conc; // model & CAMS give CO in µg/m³; CPCB uses mg/m³
    const b = BP[p];
    for (let i = 0; i < b.length; i++) {
      const [lo, hi] = b[i];
      if (c <= hi || i === b.length - 1) {
        const [ilo, ihi] = IR[i];
        return Math.min(500, Math.round(ilo + ((ihi - ilo) * (Math.min(c, hi) - lo)) / (hi - lo)));
      }
    }
    return null;
  };
  /** CPCB rule: AQI = max sub-index, needs ≥3 pollutants including PM2.5 or PM10. */
  V.computeAQI = (conc) => {
    const subs = {};
    V.POLL.forEach((p) => { const s = V.subIndex(p, conc?.[p]); if (s != null) subs[p] = s; });
    const keys = Object.keys(subs);
    const valid = keys.length >= 3 && (subs['PM2.5'] != null || subs.PM10 != null);
    if (!keys.length) return { aqi: null, subs, dominant: null, valid: false, cat: null };
    const dominant = keys.reduce((a, b) => (subs[a] >= subs[b] ? a : b));
    const aqi = subs[dominant];
    return { aqi, subs, dominant, valid, cat: V.cat(aqi) };
  };
  V.aqiColor = (aqi) => V.cat(aqi)?.color || '#6b84a6';
  /** Text colour for a severity/pollutant colour: darker in light mode so small text stays readable. */
  V.tc = (hex) => {
    if (!hex || document.documentElement.dataset.theme !== 'light' || hex[0] !== '#') return hex;
    const n = parseInt(hex.slice(1, 7), 16), f = (x) => Math.round(x * 0.58);
    return '#' + [f(n >> 16), f((n >> 8) & 255), f(n & 255)].map((x) => x.toString(16).padStart(2, '0')).join('');
  };

  /* ---------- generic helpers ---------- */
  V.$ = (s, r = document) => r.querySelector(s);
  V.$$ = (s, r = document) => [...r.querySelectorAll(s)];
  V.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  V.fmt = (n, d = 1) => (n == null || isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: 0 }));
  V.iso = (d) => { const x = new Date(d); return new Date(x.getTime() - x.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
  V.today = () => V.iso(new Date());
  V.addDays = (iso, n) => { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + n); return V.iso(d); };
  V.shortDate = (iso) => new Date(iso + 'T12:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
  V.sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  V.toast = (msg, err) => {
    const t = document.createElement('div'); t.className = 'toast' + (err ? ' err' : ''); t.textContent = msg;
    V.$('#toasts').appendChild(t); setTimeout(() => t.remove(), 4500);
  };
  V.fillSelect = (sel, items, value) => {
    sel.innerHTML = items.map((i) => { const [v, l] = Array.isArray(i) ? i : [i, i]; return `<option value="${V.esc(v)}">${V.esc(l)}</option>`; }).join('');
    if (value != null) sel.value = value;
  };
  V.pool = async (tasks, n = 4) => {
    const out = new Array(tasks.length); let i = 0;
    await Promise.all(Array.from({ length: Math.min(n, tasks.length) }, async () => {
      while (i < tasks.length) { const k = i++; try { out[k] = await tasks[k](); } catch (e) { out[k] = { error: e }; } }
    }));
    return out;
  };
  V.haversine = (a, b) => {
    const R = 6371, r = Math.PI / 180, dl = (b[0] - a[0]) * r, dn = (b[1] - a[1]) * r;
    const h = Math.sin(dl / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dn / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(h));
  };
  V.nearestCity = (lat, lon) => {
    let best = null;
    V.cities.forEach((c) => { const p = V.COORDS[c]; if (!p) return; const d = V.haversine([lat, lon], p); if (!best || d < best.km) best = { city: c, km: d }; });
    return best;
  };
  V.md = (txt) => {
    let h = V.esc(txt || '');
    h = h.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*(?!\s)(.+?)\*/g, '$1<i>$2</i>');
    h = h.replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    const lines = h.split(/\n/); let out = '', inList = false;
    lines.forEach((l) => {
      const m = l.match(/^\s*(?:[-•*]|\d+\.)\s+(.*)/);
      if (m) { if (!inList) { out += '<ul>'; inList = true; } out += `<li>${m[1]}</li>`; }
      else { if (inList) { out += '</ul>'; inList = false; } if (l.trim()) out += `<p>${l.replace(/^#+\s*/, '')}</p>`; }
    });
    return out + (inList ? '</ul>' : '');
  };

  /* ---------- event bus + shared state ---------- */
  const listeners = {};
  V.on = (e, f) => ((listeners[e] ||= []).push(f));
  V.emit = (e, d) => (listeners[e] || []).forEach((f) => { try { f(d); } catch (err) { console.error(err); } });
  V.state = { city: V.store.get('city', 'Hyderabad'), pollutant: 'PM2.5', model: {}, live: null, modelAqi: null, liveAqi: null };
  V.setSeverity = (aqi) => {
    const c = V.cat(aqi);
    document.documentElement.dataset.sev = c ? c.key : 'none';
    V.emit('severity', { aqi, cat: c });
  };

  /* ---------- backend (FastAPI on Render) ---------- */
  let woke = false;
  V.api = async (path, opts = {}) => {
    try { return await apiOnce(path, opts); }
    catch (e) {
      const transient = !e.status || [502, 503, 504].includes(e.status);
      if (!transient || opts.retried || e.message === 'Backend timed out') throw e;
      await V.sleep(3000); return apiOnce(path, { ...opts, retried: true });
    }
  };
  const apiOnce = async (path, { method = 'GET', body, params, timeout = 90000, headers = {} } = {}) => {
    const url = new URL(V.cfg.api.replace(/\/$/, '') + path);
    if (params) Object.entries(params).forEach(([k, v]) => v != null && url.searchParams.set(k, v));
    const ctl = new AbortController(); const to = setTimeout(() => ctl.abort(), timeout);
    const slow = !woke && setTimeout(() => { V.$('#wakeBanner').hidden = false; V.$('#backendStatus').className = 'status-dot wait'; }, 3500);
    try {
      const res = await fetch(url, { method, signal: ctl.signal, headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers }, body: body ? JSON.stringify(body) : undefined });
      woke = true; V.$('#wakeBanner').hidden = true; V.$('#backendStatus').className = 'status-dot ok';
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { const e = new Error(typeof data.detail === 'string' ? data.detail : `HTTP ${res.status}`); e.status = res.status; throw e; }
      return data;
    } catch (e) {
      if (e.name === 'AbortError') e.message = 'Backend timed out';
      else if (!e.status && /fetch|network|load failed/i.test(e.message)) e.message = 'Could not reach the backend (Render waking up or crashed, CORS, or offline)';
      if (!e.status) { V.$('#backendStatus').className = 'status-dot bad'; V.$('#wakeBanner').hidden = true; }
      throw e;
    } finally { clearTimeout(to); clearTimeout(slow); }
  };
  const cache = new Map();
  const memo = (key, fn) => { if (!cache.has(key)) cache.set(key, fn().catch((e) => { cache.delete(key); throw e; })); return cache.get(key); };
  V.backend = {
    preview: (city, date, pollutant) => memo(`pv|${city}|${date}|${pollutant}`, () => V.api('/predict/preview', { method: 'POST', body: { city, date, pollutant } })),
    previewAll: async (city, date) => {
      const res = await Promise.all(V.POLL.map((p) => V.backend.preview(city, date, p).catch((e) => ({ error: e.message }))));
      return Object.fromEntries(V.POLL.map((p, i) => [p, res[i]]));
    },
    snapshot: (date, before = 7, after = 7) => memo(`snap|${date}|${before}|${after}`, () => V.api('/snapshot', { params: { date, before, after }, timeout: 120000 })),
    cities: () => V.api('/cities'),
    modelInfo: () => V.api('/model/info'),
    history: () => V.api('/history'),
    statistics: () => V.api('/statistics'),
    predictCached: async (city, date, pollutant) => {
      try { return await V.api('/predict/cached', { method: 'POST', body: { city, date, pollutant } }); }
      catch (e) {
        if (e.status !== 404 && e.status !== 405) throw e;
        // Older deployment without /predict/cached: search stored history, else create via POST /predict.
        const hist = await V.api('/history');
        const hit = hist.find((r) => r.city.toLowerCase() === city.toLowerCase() && r.date === date && r.pollutant === pollutant);
        if (hit) return { ...hit, source: 'database', database_status: 'Retrieved from MySQL (already predicted)' };
        return { ...(await V.api('/predict', { method: 'POST', body: { city, date, pollutant } })), source: 'model' };
      }
    },
    /** Store all six pollutant predictions in MySQL (re-uses rows that already exist). */
    saveAll: async (city, date) => {
      const res = await Promise.all(V.POLL.map((p) => V.backend.predictCached(city, date, p).catch((e) => ({ error: e.message }))));
      return Object.fromEntries(V.POLL.map((p, i) => [p, res[i]]));
    },
    /** Record what the user entered (and the live reading at that moment) in user_queries. */
    logQuery: (b) => V.api('/queries', { method: 'POST', body: b }).catch((e) => { if (e.status !== 404) console.warn('query log:', e.message); return null; }),
    queries: (limit = 50) => V.api('/queries', { params: { limit } }),
    news: (place, topic) => memo(`news|${place}|${topic}`, () => V.api('/news', { params: { place, topic, limit: 9 }, timeout: 30000 })),
    update: (id, body, key) => V.api(`/history/${id}`, { method: 'PUT', body, headers: { 'X-Admin-Key': key } }),
    remove: (id, key) => V.api(`/history/${id}`, { method: 'DELETE', headers: { 'X-Admin-Key': key } }),
    alerts: {
      list: (user) => V.api('/user-alerts', { params: { user_name: user } }),
      create: (b) => V.api('/user-alerts', { method: 'POST', body: b }),
      update: (id, b) => V.api(`/user-alerts/${id}`, { method: 'PUT', body: b }),
      remove: (id, user) => V.api(`/user-alerts/${id}`, { method: 'DELETE', params: { user_name: user } }),
    },
  };
  V.clearCache = () => cache.clear();

  /* ---------- Render model = the main source for every calculated value ---------- */
  /** Model predictions for every city on a date, from one cached GET /snapshot (today uses the ±7-day window). */
  V.modelDay = async (date = V.today()) => {
    const snap = date === V.today() ? await V.backend.snapshot(date, 7, 7) : await V.backend.snapshot(date, 0, 0);
    const i = snap.dates.indexOf(date), out = {};
    V.cities.forEach((c) => {
      if (!snap.cities[c]) return;
      const conc = Object.fromEntries(V.POLL.map((p) => [p, snap.cities[c][p]?.[i] ?? null]));
      out[c] = { conc, aqi: V.computeAQI(conc) };
    });
    return out;
  };
  /** Daily model series for one city over the ±7-day window: [{date, conc, aqi}] */
  V.modelSeries = async (city, date = V.today()) => {
    const snap = await V.backend.snapshot(date, 7, 7);
    return snap.dates.map((d, i) => { const conc = Object.fromEntries(V.POLL.map((p) => [p, snap.cities[city]?.[p]?.[i] ?? null])); return { date: d, conc, aqi: V.computeAQI(conc) }; });
  };
  /** Model series (±7 days) at any point: each day interpolated from all model cities. */
  V.modelSeriesAt = async (lat, lon, date = V.today()) => {
    const snap = await V.backend.snapshot(date, 7, 7);
    return snap.dates.map((d, i) => {
      const day = {}; V.cities.forEach((c) => { if (snap.cities[c]) day[c] = { conc: Object.fromEntries(V.POLL.map((p) => [p, snap.cities[c][p]?.[i] ?? null])) }; });
      return { date: d, ...V.modelAt(day, lat, lon) };
    });
  };
  /** Inverse-distance interpolation of the model's city predictions to any point. */
  V.modelAt = (day, lat, lon, power = 2) => {
    const conc = {};
    V.POLL.forEach((p) => {
      let num = 0, den = 0;
      Object.entries(day).forEach(([c, r]) => {
        const v = r.conc[p]; if (v == null || !V.COORDS[c]) return;
        const d = Math.max(5, V.haversine([lat, lon], V.COORDS[c])), w = 1 / d ** power; num += w * v; den += w;
      });
      conc[p] = den ? num / den : null;
    });
    return { conc, aqi: V.computeAQI(conc) };
  };

  /* ---------- live readings: Open-Meteo Air Quality (Copernicus CAMS), no key ---------- */
  const OM = 'https://air-quality-api.open-meteo.com/v1/air-quality';
  const OM_VARS = V.POLL.map((p) => V.POLL_INFO[p].om).concat(['aerosol_optical_depth', 'dust', 'uv_index']);
  const rolling8 = (arr) => arr.map((_, i) => { const w = arr.slice(Math.max(0, i - 7), i + 1).filter((v) => v != null); return w.length >= 4 ? w.reduce((a, b) => a + b, 0) / w.length : null; });
  const mean = (a) => { const v = a.filter((x) => x != null); return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null; };
  const max = (a) => { const v = a.filter((x) => x != null); return v.length ? Math.max(...v) : null; };
  /** Turn hourly CAMS series into the dataset's daily definitions (means; 8-hour max for O3 and CO). */
  function shape(j) {
    const h = j.hourly; const t = h.time;
    const r8 = {}; ['O3', 'CO'].forEach((p) => (r8[p] = rolling8(h[V.POLL_INFO[p].om])));
    const nowIso = j.current?.time || new Date().toISOString().slice(0, 13);
    let now = t.findIndex((x) => x > nowIso); now = now === -1 ? t.length - 1 : Math.max(0, now - 1);
    const win = (arr) => arr.slice(Math.max(0, now - 23), now + 1);
    const current = {};
    V.POLL.forEach((p) => { const info = V.POLL_INFO[p]; current[p] = info.agg === 'mean' ? mean(win(h[info.om])) : max(win(r8[p])); });
    const extra = { aod: mean(win(h.aerosol_optical_depth || [])), dust: mean(win(h.dust || [])), uv: max(win(h.uv_index || [])) };
    const days = [...new Set(t.map((x) => x.slice(0, 10)))];
    const daily = days.map((d) => {
      const idx = t.map((x, i) => (x.startsWith(d) ? i : -1)).filter((i) => i >= 0);
      const row = { date: d, future: idx[0] > now };
      V.POLL.forEach((p) => { const info = V.POLL_INFO[p]; row[p] = info.agg === 'mean' ? mean(idx.map((i) => h[info.om][i])) : max(idx.map((i) => r8[p][i])); });
      return row;
    });
    const instant = {}; V.POLL.forEach((p) => (instant[p] = j.current?.[V.POLL_INFO[p].om] ?? null));
    return { lat: j.latitude, lon: j.longitude, time: j.current?.time, current, instant, extra, daily, hourly: h, nowIndex: now, aqi: V.computeAQI(current) };
  }
  /** Live readings are used ONLY by the Trends section (as the "actual" for flagged episodes). */
  V.live = {
    at: async (lat, lon, opts = {}) => liveAt(lat, lon, opts),
    range: async (lat, lon, s, e) => liveRange(lat, lon, s, e),
  };
  const liveAt = (lat, lon, { past = 7, future = 7 } = {}) => memo(`om|${lat.toFixed(3)}|${lon.toFixed(3)}|${past}|${future}|${new Date().getHours()}`, async () => {
      const u = `${OM}?latitude=${lat}&longitude=${lon}&hourly=${OM_VARS.join(',')}&current=${OM_VARS.join(',')}&past_days=${past}&forecast_days=${Math.max(1, future)}&timezone=auto`;
      const r = await fetch(u); if (!r.ok) throw new Error('Live air-quality service unavailable');
      return shape(await r.json());
    });
  /** Daily series for an explicit date range (past observations), same daily definitions as the dataset. */
  const liveRange = (lat, lon, start, end) => memo(`omr|${lat}|${lon}|${start}|${end}`, async () => {
      const u = `${OM}?latitude=${lat}&longitude=${lon}&hourly=${OM_VARS.join(',')}&start_date=${start}&end_date=${end}&timezone=auto`;
      const r = await fetch(u); if (!r.ok) throw new Error('Live air-quality history unavailable for that range');
      return shape(await r.json());
    });
  V.geocode = async (q) => {
    const r = await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q.split(',')[0].trim())}&count=5&language=en&format=json`);
    const j = await r.json(); const list = j.results || [];
    const hint = q.split(',').slice(1).join(' ').toLowerCase().trim();
    return (hint && list.find((x) => `${x.admin1} ${x.country}`.toLowerCase().includes(hint))) || list.find((x) => x.country_code === 'IN') || list[0] || null;
  };
  V.reverse = async (lat, lon) => {
    try {
      const r = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}&zoom=10&accept-language=en`);
      const j = await r.json(); const a = j.address || {};
      return [a.city || a.town || a.village || a.suburb || a.county || a.state_district, a.state].filter(Boolean).join(', ') || j.display_name || null;
    } catch { return null; }
  };

  /* ---------- Gemini (Google Generative Language API) ---------- */
  V.hasKey = () => !!V.cfg.key;
  const hash = (s) => { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0; return h.toString(36); };
  V.geminiUsage = () => V.store.get('gcount|' + V.today(), 0);
  V.geminiBlocked = () => { const t = V.store.get('gblock', 0); return t > Date.now() ? t : 0; };
  /** Gemini call with a same-day answer cache (no quota used on repeats) and a cooldown after quota errors. */
  V.gemini = async (prompt, opts = {}) => {
    if (!V.cfg.key) throw new Error('Add your Gemini API key in Settings (⚙) to use this.');
    const cacheable = !opts.history?.length && opts.cache !== false;
    const ck = 'g|' + V.today() + '|' + hash(V.cfg.model + (opts.system || '') + prompt);
    if (cacheable) { const hit = V.store.get(ck, null); if (hit) return { ...hit, cached: true }; }
    const until = V.geminiBlocked();
    if (until) throw Object.assign(new Error(`Gemini daily free quota used up — available again around ${new Date(until).toLocaleString('en-IN', { weekday: 'short', hour: '2-digit', minute: '2-digit' })}. Model predictions still work.`), { quota: true });
    try {
      const r = await geminiRaw(prompt, opts);
      V.store.set('gcount|' + V.today(), V.geminiUsage() + 1);
      if (cacheable && r.text) {
        V.store.set(ck, r);
        const keys = V.store.get('gkeys', []).concat(ck); while (keys.length > 80) { try { localStorage.removeItem('vayura.' + keys.shift()); } catch { /* ignore */ } } V.store.set('gkeys', keys);
      }
      return r;
    } catch (e) {
      if (e.status === 429 || /quota|rate.?limit/i.test(e.message)) {
        const m = e.message.match(/retry in (?:(\d+)h)?(?:(\d+)m)?([\d.]+)?s?/i);
        const ms = m ? ((+m[1] || 0) * 3600 + (+m[2] || 0) * 60 + (+m[3] || 0)) * 1000 : 60000;
        V.store.set('gblock', Date.now() + Math.max(ms, 30000));
        throw Object.assign(new Error(`Gemini free quota reached (${/per ?day|PerDay/i.test(e.message) ? 'daily limit' : 'rate limit'}). Try again around ${new Date(Date.now() + ms).toLocaleString('en-IN', { weekday: 'short', hour: '2-digit', minute: '2-digit' })}, use another model/key in Settings, or enable billing.`), { quota: true });
      }
      throw e;
    }
  };
  /** Checks the key and model name without using generate quota. */
  V.geminiCheck = async () => {
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(V.cfg.model)}?key=${encodeURIComponent(V.cfg.key)}`);
    const j = await r.json(); if (!r.ok) throw new Error(j.error?.message || `HTTP ${r.status}`);
    return j;
  };
  const geminiRaw = async (prompt, { system, search = true, history = [], temperature = 0.6 } = {}) => {
    const body = { contents: [...history, { role: 'user', parts: [{ text: prompt }] }], generationConfig: { temperature } };
    if (system) body.systemInstruction = { parts: [{ text: system }] };
    if (search) body.tools = [{ google_search: {} }];
    const call = async (b) => {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(V.cfg.model)}:generateContent?key=${encodeURIComponent(V.cfg.key)}`,
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });
      const j = await r.json(); if (!r.ok) throw Object.assign(new Error(j.error?.message || `Gemini HTTP ${r.status}`), { status: r.status });
      return j;
    };
    let j;
    try { j = await call(body); }
    catch (e) { if (search && e.status === 400) { delete body.tools; j = await call(body); } else throw e; }
    const cand = j.candidates?.[0];
    const text = (cand?.content?.parts || []).map((p) => p.text || '').join('').trim();
    const sources = (cand?.groundingMetadata?.groundingChunks || []).map((c) => c.web).filter(Boolean);
    return { text, sources };
  };
  V.parseJSON = (text) => {
    const m = text.match(/```(?:json)?\s*([\s\S]*?)```/); const s = m ? m[1] : text;
    const a = s.indexOf('['), o = s.indexOf('{');
    const start = a === -1 ? o : o === -1 ? a : Math.min(a, o);
    const end = Math.max(s.lastIndexOf(']'), s.lastIndexOf('}'));
    if (start === -1 || end === -1) throw new Error('No JSON in Gemini reply');
    return JSON.parse(s.slice(start, end + 1));
  };
  V.sourcesHTML = (src) => (src?.length ? `<div class="sources">${src.slice(0, 6).map((s) => `<a href="${V.esc(s.uri)}" target="_blank" rel="noopener" title="${V.esc(s.title)}">${V.esc(s.title || 'source')}</a>`).join('')}</div>` : '');
  V.needKey = (box) => { box.innerHTML = '<span class="muted">Add your Gemini API key in Settings (⚙) to enable this.</span>'; };
  /** Put a "Ask Gemini" button in a box; the request only runs when clicked. */
  V.gemButton = (box, label, fn) => {
    if (!V.hasKey()) return V.needKey(box);
    box.innerHTML = `<button class="btn small">✨ ${V.esc(label)}</button> <span class="small muted">uses 1 Gemini request (repeats today are free)</span>`;
    box.querySelector('button').onclick = fn;
  };

  /** Context string describing current conditions, used to tune Gemini answers. */
  V.context = () => {
    const s = V.state; const m = s.model || {};
    const lines = V.POLL.map((p) => `${p}: ${V.fmt(m[p]?.predicted_amount)} µg/m³ (risk ${m[p]?.pollution_risk || 'n/a'}, trend ${m[p]?.pollution_trend || 'n/a'})`);
    return `City: ${s.city}. Date: ${s.date || V.today()}. Vayura model AQI (CPCB): ${s.modelAqi?.aqi ?? 'n/a'} (${s.modelAqi?.cat?.name || 'n/a'}, dominant ${s.modelAqi?.dominant || 'n/a'}). Model AQI tomorrow: ${s.tomorrowAqi?.aqi ?? 'n/a'}.\nModel predictions:\n${lines.join('\n')}`;
  };

  /* ---------- map tiles: no API key needed. OpenStreetMap first, Esri if OSM fails ---------- */
  V.TILES = [
    { url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', attribution: '&copy; OpenStreetMap contributors', maxZoom: 19 },
    { url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', attribution: 'Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors', maxZoom: 19 },
  ];
  V.baseLayer = (map, i = 0) => {
    const t = V.TILES[i], layer = L.tileLayer(t.url, { attribution: t.attribution, maxZoom: t.maxZoom }).addTo(map);
    let errors = 0;
    layer.on('tileerror', () => {
      if (++errors === 4 && V.TILES[i + 1]) { map.removeLayer(layer); V.baseLayer(map, i + 1); }
    });
    return layer;
  };

  /* ---------- small SVG/Chart helpers ---------- */
  V.charts = {};
  const css = (n) => getComputedStyle(document.body).getPropertyValue(n).trim();
  const chartColors = () => ({ text: css('--text'), muted: css('--muted'), grid: css('--line'), tip: css('--card-solid') });
  function paint(chart) {
    const c = chartColors(), o = chart.options;
    o.plugins.legend.labels.color = c.text; o.plugins.tooltip.backgroundColor = c.tip; o.plugins.tooltip.titleColor = c.text; o.plugins.tooltip.bodyColor = c.text;
    Object.values(o.scales || {}).forEach((sc) => { sc.ticks.color = c.muted; sc.grid.color = c.grid; });
  }
  V.chart = (id, cfg) => {
    if (V.charts[id]) V.charts[id].destroy();
    const base = {
      responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
      plugins: { legend: { labels: { boxWidth: 12 } }, tooltip: {} },
      scales: { x: { ticks: {}, grid: {} }, y: { ticks: {}, grid: {} } },
    };
    const extra = cfg.options || {};
    cfg.options = { ...base, ...extra, plugins: { ...base.plugins, ...(extra.plugins || {}), legend: { ...base.plugins.legend, ...(extra.plugins?.legend || {}), labels: { ...base.plugins.legend.labels, ...(extra.plugins?.legend?.labels || {}) } } } };
    V.charts[id] = new Chart(document.getElementById(id), cfg);
    paint(V.charts[id]); V.charts[id].update('none');
    return V.charts[id];
  };

  /* ---------- light / dark mode ---------- */
  V.setTheme = (t) => {
    document.documentElement.dataset.theme = t; V.store.set('theme', t);
    const b = document.getElementById('themeBtn'); if (b) { b.textContent = t === 'dark' ? '☀️' : '🌙'; b.title = t === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'; }
    Object.values(V.charts).forEach((c) => { paint(c); c.update('none'); });
    if (V.state.modelAqi) V.gauge(document.getElementById('ovGauge'), V.state.modelAqi.aqi);
    V.emit('theme', t);
  };
  V.gauge = (svg, aqi) => {
    const a = Math.min(500, aqi || 0) / 500, ang = Math.PI * (1 - a), x = 100 + 78 * Math.cos(ang), y = 105 - 78 * Math.sin(ang);
    const arcs = V.CATS.map((c, i) => {
      const lo = [0, 50, 100, 200, 300, 400][i] / 500, hi = [50, 100, 200, 300, 400, 500][i] / 500;
      const p = (t) => [100 + 78 * Math.cos(Math.PI * (1 - t)), 105 - 78 * Math.sin(Math.PI * (1 - t))];
      const [x1, y1] = p(lo), [x2, y2] = p(hi);
      return `<path d="M${x1} ${y1} A78 78 0 0 1 ${x2} ${y2}" stroke="${c.color}" stroke-width="14" fill="none" opacity=".85"/>`;
    }).join('');
    const fg = css('--text') || '#f5efe4', mu = css('--muted') || '#a9bfdc';
    svg.innerHTML = `${arcs}<line x1="100" y1="105" x2="${x}" y2="${y}" stroke="${fg}" stroke-width="4" stroke-linecap="round" style="transition:all .8s"/><circle cx="100" cy="105" r="7" fill="${fg}"/>
      <text x="22" y="120" fill="${mu}" font-size="10">0</text><text x="168" y="120" fill="${mu}" font-size="10">500</text>`;
  };
})();
