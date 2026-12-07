/* Boot: tabs, theme, settings, stakeholder roles, select lists from the model API. */
(function () {
  const V = window.V, $ = V.$;

  function showTab(t) {
    V.$$('#tabs button').forEach((b) => { const on = b.dataset.tab === t; b.classList.toggle('active', on); b.setAttribute('aria-current', on ? 'page' : 'false'); });
    V.$$('.tab-panel').forEach((p) => p.classList.toggle('active', p.id === 'tab-' + t));
    V.emit('tabShown', t); window.scrollTo({ top: 0 });
  }
  $('#tabs').addEventListener('click', (e) => { const b = e.target.closest('button[data-tab]'); if (b) showTab(b.dataset.tab); });
  V.on('tab', showTab);

  /* theme */
  V.setTheme(document.documentElement.dataset.theme === 'light' ? 'light' : 'dark');
  $('#themeBtn').addEventListener('click', () => V.setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));

  const ROLE = {
    citizen: ['overview', "Citizen view: today's air, alerts and your lung health."],
    traveller: ['blog', 'Traveller view: try Tourism to find clean-air places.'],
    planner: ['govt', 'Planner view: suitability maps for wildlife, transport, business and solar.'],
    researcher: ['trends', 'Researcher view: compare cities and check the model against actuals.'],
  };
  $('#roleSelect').addEventListener('change', (e) => {
    const r = e.target.value; document.body.dataset.role = r; V.store.set('role', r);
    showTab(ROLE[r][0]); if (r === 'traveller') V.$('#blogSeg button[data-b="tourism"]').click(); V.aira.bubble(ROLE[r][1]);
  });

  /* settings */
  const dlg = $('#settings');
  const cleanUrl = (u) => u.trim().replace(/\/docs\/?$/, '').replace(/\/+$/, '');
  $('#settingsBtn').addEventListener('click', () => { $('#setApi').value = V.cfg.api; $('#setKey').value = V.cfg.key; $('#setModel').value = V.cfg.model; $('#setOut').textContent = ''; dlg.showModal(); });
  $('#setSave').addEventListener('click', () => {
    const api = cleanUrl($('#setApi').value) || V.cfg.api, key = $('#setKey').value.trim(), model = $('#setModel').value.trim() || 'gemini-2.5-flash';
    if (key !== V.cfg.key || model !== V.cfg.model) V.store.set('gblock', 0);
    const apiChanged = api !== V.cfg.api;
    Object.assign(V.cfg, { api, key, model });
    V.store.set('api', api); V.store.set('key', key); V.store.set('model', model);
    V.toast('Settings saved');
    if (apiChanged) { V.clearCache(); V.overview.run(); }
  });
  $('#setTest').addEventListener('click', async () => {
    const out = $('#setOut'); out.innerHTML = '<span class="spin"></span> testing…';
    const prev = { ...V.cfg };
    V.cfg.api = cleanUrl($('#setApi').value); V.cfg.key = $('#setKey').value.trim(); V.cfg.model = $('#setModel').value.trim() || 'gemini-2.5-flash';
    const lines = [];
    try { const h = await V.api('/health'); lines.push(`✅ Model API: ${h.status}, ${h.models_loaded} models, database ${h.database}`); } catch (e) { lines.push(`❌ Model API: ${e.message}`); }
    try { const d = await V.modelDay(V.today()); lines.push(`✅ Predictions: ${Object.keys(d).length} cities for today`); } catch (e) { lines.push('❌ Predictions (/snapshot): ' + e.message); }
    if (V.cfg.key) {
      try { const m = await V.geminiCheck(); const b = V.geminiBlocked(); lines.push(`✅ Gemini (optional): key valid · ${m.displayName || V.cfg.model} · ${V.geminiUsage()} used today${b ? ` · resting until ${new Date(b).toLocaleString('en-IN')}` : ''}`); }
      catch (e) { lines.push('⚠️ Gemini (optional): ' + e.message); }
    } else lines.push('⚪ Gemini off — Aira uses her built-in answers');
    Object.assign(V.cfg, prev);
    out.innerHTML = lines.map(V.esc).join('<br>');
  });

  
async function boot() {
  try {
    const r = await V.backend.cities();

    if (r.cities?.length) {
      V.cities = r.cities;
    }
  } catch (e) {
    V.toast(
      'Model API not reachable yet: ' + e.message,
      true
    );
  }

  V.backend.modelInfo()
    .then(m =>
      Object.entries(m.pollutants || {})
        .forEach(([p, x]) => {
          V.THRESH[p] = x.threshold;
        })
    )
    .catch(() => {
      /* Use bundled model thresholds */
    });

  const city = V.cities.includes(V.state.city)
    ? V.state.city
    : V.cities[0];

  const others = V.cities.filter(
    c => c !== city
  );

  [
    ['#ovCity', city],
    ['#trA', city],
    ['#trB', others.includes('Delhi')
      ? 'Delhi'
      : others[0]],
    ['#mvCity', city],
    ['#exCity', city],
    ['#uaCity', city]

  ].forEach(([s, v]) =>
    V.fillSelect($(s), V.cities, v)
  );

  ['#ovPollutant', '#mvP'].forEach(s =>
    V.fillSelect($(s), V.POLL, 'PM2.5')
  );

  V.fillSelect(
    $('#trP'),
    ['AQI', ...V.POLL],
    'PM2.5'
  );

  V.fillSelect(
    $('#uaP'),
    ['AQI', ...V.POLL],
    'AQI'
  );

  const today = V.today();

  ['#ovDate', '#tourDate', '#mvEnd']
    .forEach(s => {
      $(s).value = today;
    });

  V.alerts.init();
  V.lung.init();

  const role = V.store.get(
    'role',
    'citizen'
  );

  $('#roleSelect').value = role;
  document.body.dataset.role = role;

  V.overview.run();
}

  boot();
})();
