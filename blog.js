
/* Vayura Blog & Travel
   GNews through Render API
   Air quality awareness and clean-air tourism
*/

(function () {

  const V = window.V, $ = V.$;
  let lastPlace = '';
  let newsRequestId = 0;

  // ==========================================
  // CITY METADATA
  // ==========================================

  const META = {
    Agartala: ['Tripura', 'northeast'],
    Agra: ['Uttar Pradesh', 'north heritage'],
    Ahmedabad: ['Gujarat', 'west heritage'],
    Amritsar: ['Punjab', 'north heritage spiritual'],
    Bengaluru: ['Karnataka', 'south city gardens'],
    Bhopal: ['Madhya Pradesh', 'central lakes'],
    Bhubaneswar: ['Odisha', 'east heritage temples'],
    Chandigarh: ['Punjab Haryana', 'north city gardens'],
    Chennai: ['Tamil Nadu', 'south beach coastal'],
    Coimbatore: ['Tamil Nadu', 'south hills gateway nilgiris'],
    Dehradun: ['Uttarakhand', 'north hills mountains'],
    Delhi: ['Delhi', 'north heritage city'],
    Gangtok: ['Sikkim', 'northeast hills mountains himalaya'],
    Guwahati: ['Assam', 'northeast river wildlife'],
    Gwalior: ['Madhya Pradesh', 'central heritage fort'],
    Hyderabad: ['Telangana', 'south heritage food'],
    Imphal: ['Manipur', 'northeast hills lakes'],
    Indore: ['Madhya Pradesh', 'central food'],
    Jaipur: ['Rajasthan', 'west north heritage desert'],
    Jammu: ['Jammu and Kashmir', 'north hills spiritual'],
    Jodhpur: ['Rajasthan', 'west heritage desert'],
    Kanpur: ['Uttar Pradesh', 'north'],
    Kochi: ['Kerala', 'south beach coastal backwaters'],
    Kolkata: ['West Bengal', 'east heritage food'],
    Leh: ['Ladakh', 'north hills mountains himalaya adventure'],
    Lucknow: ['Uttar Pradesh', 'north heritage food'],
    Ludhiana: ['Punjab', 'north'],
    Madurai: ['Tamil Nadu', 'south heritage temples'],
    Mangaluru: ['Karnataka', 'south beach coastal'],
    Mumbai: ['Maharashtra', 'west beach coastal city'],
    Mysuru: ['Karnataka', 'south heritage palaces'],
    Nagpur: ['Maharashtra', 'central wildlife'],
    Nashik: ['Maharashtra', 'west vineyards spiritual'],
    Panaji: ['Goa', 'west beach coastal'],
    Patna: ['Bihar', 'east heritage'],
    'Port Blair': ['Andaman and Nicobar', 'island beach coastal diving'],
    Prayagraj: ['Uttar Pradesh', 'north spiritual river'],
    Puducherry: ['Puducherry', 'south beach coastal heritage'],
    Pune: ['Maharashtra', 'west hills forts'],
    Raipur: ['Chhattisgarh', 'central waterfalls'],
    Ranchi: ['Jharkhand', 'east waterfalls hills'],
    Shillong: ['Meghalaya', 'northeast hills waterfalls'],
    Shimla: ['Himachal Pradesh', 'north hills mountains himalaya'],
    Srinagar: ['Jammu and Kashmir', 'north hills lakes himalaya'],
    Surat: ['Gujarat', 'west coastal'],
    Thiruvananthapuram: ['Kerala', 'south beach coastal'],
    Vadodara: ['Gujarat', 'west heritage'],
    Varanasi: ['Uttar Pradesh', 'north spiritual river heritage'],
    Vijayawada: ['Andhra Pradesh', 'south river temples'],
    Visakhapatnam: ['Andhra Pradesh', 'south beach coastal hills'],
  };

  // ==========================================
  // SEARCH SYNONYMS
  // ==========================================

  const SYN = {
    hill: 'hills',
    hills: 'hills',
    mountain: 'mountains',
    mountains: 'mountains',
    beach: 'beach',
    beaches: 'beach',
    sea: 'coastal',
    coast: 'coastal',
    temple: 'temples',
    temples: 'temples',
    heritage: 'heritage',
    history: 'heritage',
    north: 'north',
    south: 'south',
    east: 'east',
    west: 'west',
    central: 'central',
    northeast: 'northeast',
    'north-east': 'northeast',
    island: 'island',
    lake: 'lakes',
    lakes: 'lakes',
    wildlife: 'wildlife',
    food: 'food',
    spiritual: 'spiritual',
    desert: 'desert',
    waterfall: 'waterfalls',
    waterfalls: 'waterfalls',
    adventure: 'adventure',
    snow: 'himalaya',
    himalaya: 'himalaya'
  };

  const matches = (c, q) => {

    if (!q) return true;

    const [state, tags] = META[c] || ['', ''];

    const hay =
      `${c} ${state} ${tags}`.toLowerCase();

    const words = q.toLowerCase()
      .split(/[^a-z-]+/)
      .filter(w =>
        w.length > 2 &&
        ![
          'india', 'and', 'the', 'with',
          'near', 'places', 'place',
          'trip', 'travel'
        ].includes(w)
      );

    return !words.length ||
      words.some(w => hay.includes(SYN[w] || w));

  };

  // ==========================================
  // GNEWS API THROUGH RENDER
  // ==========================================

  async function news() {

    const place =
      $('#newsPlace').value.trim() || V.state.city;

    const topic = $('#newsFocus').value;

    const grid = $('#newsGrid');
    const stamp = $('#newsStamp');

    const requestId = ++newsRequestId;

    lastPlace = place + '|' + topic;

    grid.innerHTML =
      '<div class="skeleton"></div>'.repeat(6);

    stamp.innerHTML =
      '<span class="spin"></span>';

    // Load existing model-based awareness
    awareness(place);

    try {

      // Fetch articles from the Render GNews endpoint
      const r = await V.api('/news', {

        params: {
          place,
          topic,
          limit: 9
        },

        timeout: 60000

      });

      // Prevent old requests overwriting new searches
      if (requestId !== newsRequestId) return;

      if (!Array.isArray(r.items)) {

        throw new Error('Invalid news response');

      }

      // Handle empty article results
      if (!r.items.length) {

        grid.innerHTML = `
          <div class="card muted">

            No matching news for ${V.esc(place)}.

            Try another city or topic.

          </div>
        `;

        stamp.textContent = '';

        return;

      }

      // Generate news article cards
      grid.innerHTML = r.items.map(n => {

        // Format publication date in IST
        const date = n.published
          ? new Date(n.published)
          : null;

        const published =
          date && !isNaN(date.getTime())
            ? date.toLocaleDateString('en-IN', {

                timeZone: 'Asia/Kolkata',
                day: 'numeric',
                month: 'short',
                year: 'numeric'

              })
            : '';

        // Article image
        const image =
          /^https:\/\//i.test(n.image || '')
            ? `
              <img
                src="${V.esc(n.image)}"
                alt=""
                loading="lazy"
                referrerpolicy="no-referrer"
                style="
                  width:100%;
                  height:180px;
                  object-fit:cover;
                  border-radius:10px;
                  margin-bottom:10px;
                "
              >
            `
            : '';

        // Expand article excerpt inside Vayura
        const details =
          n.content && n.content !== n.summary
            ? `
              <details style="margin-top:12px;">

                <summary style="cursor:pointer;">
                  Read more
                </summary>

                <p style="margin-top:10px;">
                  ${V.esc(n.content)}
                </p>

              </details>
            `
            : '';

        // Optional original publisher link
        const link =
          /^https?:\/\//i.test(n.link || '')
            ? `
              <a
                href="${V.esc(n.link)}"
                target="_blank"
                rel="noopener noreferrer"
                class="small"
              >
                Original source
              </a>
            `
            : '';

        // Final article layout
        return `
          <article class="card news">

            ${image}

            <div class="meta">

              ${V.esc(n.source || 'News')}

              ${published
                ? ' · ' + V.esc(published)
                : ''}

            </div>

            <h4>
              ${V.esc(n.title || 'Untitled article')}
            </h4>

            <p>
              ${V.esc(n.summary || '')}
            </p>

            ${details}

            ${link}

          </article>
        `;

      }).join('');

      // Hide unavailable article images
      grid.querySelectorAll('img').forEach(img => {

        img.addEventListener('error', () => {

          img.hidden = true;

        });

        if (img.complete && !img.naturalWidth) {

          img.hidden = true;

        }

      });

      stamp.textContent =
        `${r.items.length} articles · Powered by GNews`;

    } catch (e) {

      if (requestId !== newsRequestId) return;

      grid.innerHTML = `
        <div class="card muted">

          News unavailable: ${V.esc(e.message)}

        </div>
      `;

      stamp.textContent = '';

    }

  }

  // ==========================================
  // AIR QUALITY AWARENESS
  // ==========================================

  async function awareness(place) {

    const box = $('#awareBox');

    box.innerHTML = '<span class="spin"></span>';

    try {

      const g = await V.geocode(place);

      if (!g) {

        throw new Error('Place not found');

      }

      const day = await V.modelDay(V.today());

      const m = V.modelAt(
        day,
        g.latitude,
        g.longitude
      );

      const a = m.aqi;

      const near = V.nearestCity(
        g.latitude,
        g.longitude
      );

      const tips = {

        good: [
          'Great day to open windows and air out your home.',
          'Ideal for outdoor exercise, cycling and kids\' play.'
        ],

        satisfactory: [
          'Fine for most outdoor plans.',
          'People with asthma should keep inhalers handy.'
        ],

        moderate: [
          'Sensitive people should shorten long or intense outdoor activity.',
          'Prefer parks and side streets over busy roads.'
        ],

        poor: [
          'Wear a well-fitted N95 outdoors.',
          'Move workouts indoors; keep windows shut in rush hours.',
          'Avoid burning leaves or garbage — report it if you see it.'
        ],

        verypoor: [
          'Limit time outside, especially children and older adults.',
          'Run a HEPA purifier; wet-mop instead of sweeping.',
          'Use public transport or car-pool to cut local emissions.'
        ],

        severe: [
          'Stay indoors as much as possible.',
          'Seek medical help for breathlessness or chest pain.',
          'Schools and offices may follow GRAP emergency measures.'
        ]

      }[a.cat?.key] || [];

      box.innerHTML = `
        <p>

          <b>
            ${V.esc(g.name)},
            ${V.esc(g.admin1 || '')}
          </b>:

          model AQI

          <b style="color:${V.tc(a.cat?.color)}">

            ${a.aqi} (${a.cat?.name})

          </b>,

          dominant ${a.dominant} at

          ${V.fmt(m.conc[a.dominant])} µg/m³ —

          ${V.POLL_INFO[a.dominant].desc}.

        </p>

        <ul>

          <li>${a.cat?.advice}</li>

          ${tips.map(t => `<li>${t}</li>`).join('')}

          <li>

            ${a.dominant === 'O3'
              ? 'Ozone peaks in the afternoon sun — go out early morning or after sunset.'
              : 'Particles and NO₂ build up at night and in rush hours — mid-day is usually cleaner.'}

          </li>

        </ul>

        <p class="small muted">

          From your model's predictions for today

          (nearest model city: ${near.city},
          ${Math.round(near.km)} km).

        </p>
      `;

    } catch (e) {

      box.textContent = e.message;

    }

  }

  // ==========================================
  // CLEAN-AIR TOURISM
  // ==========================================

  async function tourism() {

    const q = $('#tourQuery').value.trim();

    const maxA = +$('#tourMax').value || 100;

    const date =
      $('#tourDate').value || V.today();

    const rank = $('#tourRank');

    rank.innerHTML = `
      <span class="spin"></span>
      running your model for the travel date…
    `;

    try {

      const day = await V.modelDay(date);

      const rows = Object.entries(day)

        .filter(([c, r]) =>
          r.aqi.aqi != null && matches(c, q)
        )

        .map(([c, r]) => ({

          c,
          fc: r.aqi.aqi,
          cat: r.aqi.cat,
          dom: r.aqi.dominant

        }))

        .sort((a, b) => a.fc - b.fc);

      if (!rows.length) {

        rank.innerHTML = `
          <p class="muted">

            No model city matches "${V.esc(q)}".

            Try a region (south, northeast),
            a state, or a theme
            (hills, beach, heritage).

          </p>
        `;

        $('#tourIdeas').textContent = '';

        return;

      }

      const ok = rows.filter(r => r.fc <= maxA);

      const show = (
        ok.length ? ok : rows.slice(0, 6)
      ).slice(0, 12);

      rank.innerHTML = show.map(r => `

        <div class="ritem">

          <span>

            <b>${r.c}</b>

            <span class="small muted">

              ${META[r.c]?.[0] || ''} · ${r.dom}

            </span>

          </span>

          <span
            class="aqi-chip"
            style="background:${V.aqiColor(r.fc)}"
          >

            ${r.fc}

          </span>

        </div>

      `).join('') +

      (ok.length ? '' : `

        <p class="small muted">

          The model predicts no matching city under
          AQI ${maxA} on ${V.shortDate(date)}
          — showing the cleanest.

        </p>

      `);

      $('#tourIdeas').innerHTML = `

        <ul>

          ${show.slice(0, 4).map(r => `

            <li>

              <b>${r.c}</b>

              (${META[r.c]?.[0]}) —

              AQI ${r.fc}, ${r.cat.name}.

              Good for:

              ${
                (META[r.c]?.[1] || '')

                  .split(' ')

                  .filter(x => ![
                    'north',
                    'south',
                    'east',
                    'west',
                    'central',
                    'northeast'
                  ].includes(x))

                  .join(', ') || 'city break'
              }.

            </li>

          `).join('')}

        </ul>

      `;

      V.gemButton(

        $('#tourGem'),

        'More ideas with Gemini (optional)',

        () => tourPicks(q, date, maxA, show)

      );

    } catch (e) {

      rank.textContent =
        'Model unavailable: ' + e.message;

    }

  }

  // ==========================================
  // OPTIONAL GEMINI TOURISM RECOMMENDATIONS
  // ==========================================

  async function tourPicks(q, date, maxA, list) {

    const box = $('#tourGem');

    box.innerHTML = '<span class="spin"></span>';

    try {

      const r = await V.gemini(

        `A traveller wants "${q || 'anywhere in India'}"
        around ${date}, with CPCB AQI at or below ${maxA}.

        The Vayura model predicts these AQIs for that date:

        ${list.map(r => `${r.c} ${r.fc}`).join('; ')}.

        Suggest 4 destinations from or near this list:

        one line why,
        2 places to visit,
        best time of day outdoors.

        Under 150 words.`,

        {

          search: false,
          temperature: 0.6

        }

      );

      box.innerHTML = V.md(r.text);

    } catch (e) {

      box.textContent = e.message;

    }

  }

  // ==========================================
  // CHECK DESTINATION AIR QUALITY
  // ==========================================

  async function check() {

    const q = $('#tourCheck').value.trim();

    const out = $('#tourCheckOut');

    if (!q) return;

    out.innerHTML = '<span class="spin"></span>';

    try {

      const g = await V.geocode(q);

      if (!g) {

        throw new Error('Place not found');

      }

      const near = V.nearestCity(
        g.latitude,
        g.longitude
      );

      const series = await V.modelSeriesAt(
        g.latitude,
        g.longitude
      );

      const today = series.find(
        d => d.date === V.today()
      );

      const a = today.aqi;

      const fut = series

        .filter(d => d.date > V.today())

        .map(d => `

          ${V.shortDate(d.date)}

          <span
            class="aqi-chip"
            style="background:${V.aqiColor(d.aqi.aqi)}"
          >

            ${d.aqi.aqi ?? '—'}

          </span>

        `).join(' ');

      out.innerHTML = `

        <p>

          <b>
            ${V.esc(g.name)},
            ${V.esc(g.admin1 || '')}
          </b>

          — model AQI today

          <span
            class="aqi-chip"
            style="background:${a.cat?.color}"
          >

            ${a.aqi}

          </span>

          ${a.cat?.name}

          · dominant ${a.dominant}

          · nearest model city ${near.city}

          (${Math.round(near.km)} km)

        </p>

        <p>

          Next 7 days (model): ${fut}

        </p>

      `;

    } catch (e) {

      out.textContent = e.message;

    }

  }

  // ==========================================
  // EVENT LISTENERS
  // ==========================================

  $('#blogSeg').addEventListener('click', e => {

    const b = e.target.closest('button');

    if (!b) return;

    V.$$('#blogSeg button').forEach(x =>

      x.classList.toggle('active', x === b)

    );

    $('#blogNews').hidden =
      b.dataset.b !== 'news';

    $('#blogTour').hidden =
      b.dataset.b !== 'tourism';

  });

  // Get news button
  $('#newsRun').addEventListener(
    'click',
    news
  );

  // Refresh when topic changes
  $('#newsFocus').addEventListener(
    'change',
    news
  );

  // Search news using Enter
  $('#newsPlace').addEventListener(
    'keydown',
    e => e.key === 'Enter' && news()
  );

  // Tourism search button
  $('#tourRun').addEventListener(
    'click',
    tourism
  );

  // Destination air quality check
  $('#tourCheckBtn').addEventListener(
    'click',
    check
  );

  $('#tourCheck').addEventListener(
    'keydown',
    e => e.key === 'Enter' && check()
  );

  // Automatically load news when Blog tab opens
  V.on('tabShown', t => {

    if (t !== 'blog') return;

    if (!$('#newsPlace').value) {

      $('#newsPlace').value = V.state.city;

    }

    if (

      lastPlace !==
      $('#newsPlace').value + '|' +
      $('#newsFocus').value

    ) {

      news();

    }

  });

  // Synchronize city with overview
  V.on('overview', s => {

    if (

      !$('#tab-blog').classList.contains('active')

    ) {

      $('#newsPlace').value = s.city;

    }

  });

})();
