/* Aira: floating air-quality companion. Her kurta colour, pose and face follow the model's AQI band.
   Replies come from a built-in engine that reads the model's numbers; a Gemini key (optional) adds free-form answers. */
(function () {
  const V = window.V, $ = V.$;
  const MOODS = {
    none: 'your air buddy', joy: 'feeling fresh!', happy: 'breathing easy', neutral: 'a little cautious',
    worried: 'worried about the air', sad: 'coughing… not great', masked: 'mask on, stay safe',
  };
  let mood = 'none', color = '#3a78cf', speak = false, history = [], busy = false, quiz = null;

  /* ---------- character (original design: girl with side ponytail, leaf clip, kurta) ---------- */
  function shade(hex, pct) {
    const n = parseInt(hex.slice(1), 16), f = (x) => Math.max(0, Math.min(255, Math.round(x + (pct / 100) * 255)));
    return '#' + [f(n >> 16), f((n >> 8) & 255), f(n & 255)].map((x) => x.toString(16).padStart(2, '0')).join('');
  }
  function face(m, c, id) {
    const skin = '#f1c39a', skinD = '#dca27a', hair = '#3b2417', ink = '#2a1c14';
    const haze = ['worried', 'sad', 'masked'].includes(m) ? `<g opacity=".5">${[0, 1, 2, 3].map((i) => `<circle cx="${12 + i * 32}" cy="${30 + (i % 2) * 18}" r="${9 + i * 1.5}" fill="#a2927e"><animate attributeName="cy" values="${36 + (i % 2) * 18};${22 + (i % 2) * 18};${36 + (i % 2) * 18}" dur="${4 + i}s" repeatCount="indefinite"/><animate attributeName="opacity" values=".15;.6;.15" dur="${4 + i}s" repeatCount="indefinite"/></circle>`).join('')}</g>` : '';
    const sparkle = m === 'joy' ? `<g fill="#ffe9a8"><path d="M104 30 l2.5 6 6 2.5 -6 2.5 -2.5 6 -2.5 -6 -6 -2.5 6 -2.5z"><animateTransform attributeName="transform" type="rotate" from="0 104 38" to="360 104 38" dur="6s" repeatCount="indefinite"/></path><circle cx="16" cy="44" r="2.5"><animate attributeName="opacity" values="0;1;0" dur="2s" repeatCount="indefinite"/></circle></g>` : '';
    // kurta + scarf
    const body = `<path d="M34 150 L38 112 Q42 100 60 98 Q78 100 82 112 L86 150 Z" fill="${c}"/>
      <path d="M60 99 L60 150" stroke="${shade(c, -18)}" stroke-width="1.6"/><circle cx="60" cy="112" r="1.6" fill="${shade(c, 30)}"/><circle cx="60" cy="122" r="1.6" fill="${shade(c, 30)}"/>
      <path d="M44 103 Q60 114 76 103 L74 99 Q60 107 46 99 Z" fill="#fbe7c6"/>
      <rect x="55" y="88" width="10" height="12" rx="4" fill="${skinD}"/>`;
    // arms by mood
    const sleeve = shade(c, -8);
    const arms = {
      joy: `<path d="M38 112 Q24 96 22 80" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="22" cy="78" r="5" fill="${skin}"/>
            <path d="M82 112 Q96 96 98 80" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="98" cy="78" r="5" fill="${skin}"/>`,
      happy: `<path d="M38 112 Q30 128 34 142" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="34" cy="143" r="4.5" fill="${skin}"/>
            <g><animateTransform attributeName="transform" type="rotate" values="0 84 112;-14 84 112;0 84 112" dur="1.2s" repeatCount="indefinite"/>
            <path d="M82 112 Q98 100 100 86" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="100" cy="84" r="5" fill="${skin}"/></g>`,
      neutral: `<path d="M38 112 Q30 128 34 142" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="34" cy="143" r="4.5" fill="${skin}"/>
            <path d="M82 112 Q90 128 86 142" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="86" cy="143" r="4.5" fill="${skin}"/>`,
      worried: `<path d="M38 112 Q30 128 34 142" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="34" cy="143" r="4.5" fill="${skin}"/>
            <path d="M82 112 Q86 98 74 90" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="72" cy="88" r="5" fill="${skin}"/>`,
      sad: `<g class="cough"><path d="M38 112 Q28 126 40 134 Q50 138 58 130" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="58" cy="129" r="4.5" fill="${skin}"/>
            <path d="M82 112 Q84 96 66 86" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><ellipse cx="62" cy="84" rx="6.5" ry="5.5" fill="${skin}"/></g>
            <g stroke="#cbb9a2" stroke-width="2" stroke-linecap="round" fill="none"><path d="M46 80 q-6 -2 -10 -6"><animate attributeName="opacity" values="0;1;0" dur="1.6s" repeatCount="indefinite"/></path><path d="M44 86 q-8 0 -12 -2"><animate attributeName="opacity" values="0;1;0" dur="1.6s" begin=".2s" repeatCount="indefinite"/></path></g>`,
      masked: `<path d="M38 112 Q46 124 62 122" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/>
            <path d="M82 112 Q74 124 58 124" stroke="${sleeve}" stroke-width="9" stroke-linecap="round" fill="none"/><circle cx="60" cy="123" r="5" fill="${skin}"/>`,
    };
    // head
    const head = `<path d="M92 50 Q108 58 102 84 Q100 92 94 96 Q100 80 90 64 Z" fill="${hair}"><animateTransform attributeName="transform" type="rotate" values="0 92 52;6 92 52;0 92 52" dur="3s" repeatCount="indefinite"/></path>
      <circle cx="31" cy="62" r="5" fill="${skinD}"/><circle cx="89" cy="62" r="5" fill="${skinD}"/>
      <ellipse cx="60" cy="60" rx="29" ry="30" fill="${skin}"/>
      <path d="M30 58 Q30 28 60 27 Q90 28 90 58 Q84 42 70 38 Q66 46 52 44 Q40 44 30 58 Z" fill="${hair}"/>
      <g transform="translate(78 32) rotate(25)"><path d="M0 0 Q10 -8 16 2 Q8 8 0 0" fill="#69c58f"/><path d="M1 0 L14 1" stroke="#3f8f60" stroke-width="1"/></g>`;
    const cheeks = '<ellipse cx="42" cy="72" rx="6" ry="3.5" fill="#f08f8a" opacity=".45"/><ellipse cx="78" cy="72" rx="6" ry="3.5" fill="#f08f8a" opacity=".45"/>';
    const eyeY = 62;
    const openEyes = `<g class="blink"><ellipse cx="48" cy="${eyeY}" rx="5.5" ry="6.5" fill="#fff"/><ellipse cx="72" cy="${eyeY}" rx="5.5" ry="6.5" fill="#fff"/>
      <g class="aira-eye"><circle cx="48.5" cy="${eyeY + 1}" r="3.6" fill="${ink}"/><circle cx="72.5" cy="${eyeY + 1}" r="3.6" fill="${ink}"/>
      <circle cx="49.8" cy="${eyeY - .5}" r="1.2" fill="#fff"/><circle cx="73.8" cy="${eyeY - .5}" r="1.2" fill="#fff"/></g></g>`;
    const eyes = {
      joy: `<path d="M42 64 Q48 56 54 64 M66 64 Q72 56 78 64" stroke="${ink}" stroke-width="3" fill="none" stroke-linecap="round"/>`,
      sad: `<path d="M42 60 L53 64 L42 67 M78 60 L67 64 L78 67" stroke="${ink}" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`,
    }[m] || openEyes;
    const brows = {
      worried: `<path d="M41 52 L53 49 M67 49 L79 52" stroke="${hair}" stroke-width="2.6" stroke-linecap="round"/>`,
      sad: `<path d="M41 50 L53 54 M67 54 L79 50" stroke="${hair}" stroke-width="2.6" stroke-linecap="round"/>`,
      masked: `<path d="M41 51 L53 54 M67 54 L79 51" stroke="${hair}" stroke-width="2.6" stroke-linecap="round"/>`,
    }[m] || `<path d="M42 51 Q47 48 53 50 M67 50 Q73 48 78 51" stroke="${hair}" stroke-width="2.4" fill="none" stroke-linecap="round"/>`;
    const mouth = {
      none: `<path d="M53 78 Q60 83 67 78" stroke="${ink}" stroke-width="2.6" fill="none" stroke-linecap="round"/>`,
      joy: `<path d="M50 75 Q60 90 70 75 Z" fill="${ink}"/><path d="M54 81 Q60 86 66 81" fill="#ef7f7f"/>`,
      happy: `<path d="M51 76 Q60 87 69 76" stroke="${ink}" stroke-width="2.8" fill="none" stroke-linecap="round"/>`,
      neutral: `<path d="M53 80 L67 80" stroke="${ink}" stroke-width="2.6" stroke-linecap="round"/>`,
      worried: `<path d="M52 82 Q56 77 60 81 Q64 85 68 79" stroke="${ink}" stroke-width="2.6" fill="none" stroke-linecap="round"/><path d="M84 46 Q88 52 84 55 Q80 52 84 46" fill="#9fd3ff"/>`,
      sad: '',
      masked: `<path d="M36 70 Q60 64 84 70 L82 88 Q60 97 38 88 Z" fill="#eef4fa" stroke="#a9bccf" stroke-width="1.4"/><path d="M42 77 H78 M43 83 H77" stroke="#c6d4e2" stroke-width="1.4"/><path d="M36 72 L30 64 M84 72 L90 64" stroke="#eef4fa" stroke-width="2"/>
        <path d="M78 66 Q80 72 78 74 Q76 72 78 66" fill="#9fd3ff"><animate attributeName="opacity" values="0;1;0" dur="2.6s" repeatCount="indefinite"/></path>`,
    }[m] ?? '';
    return `${haze}${sparkle}${body}${arms[m] || arms.neutral}${head}${m === 'masked' ? '' : cheeks}${brows}${eyes}${mouth}`;
  }
  function render() {
    $('#airaSvg').innerHTML = face(mood, color, 'a');
    $('#airaMini').innerHTML = face(mood, color, 'b');
    $('#chatMood').textContent = MOODS[mood] || '';
  }
  document.addEventListener('mousemove', (e) => {
    V.$$('.aira-eye').forEach((g) => {
      const r = g.ownerSVGElement.getBoundingClientRect();
      const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2), d = Math.hypot(dx, dy) || 1;
      g.style.transform = `translate(${(dx / d) * 1.8}px,${(dy / d) * 1.8}px)`;
    });
  });

  function bubble(text, ms = 7000) {
    const b = $('#airaBubble'); b.textContent = text; b.hidden = false;
    $('#aira').classList.remove('bounce'); void $('#aira').offsetWidth; $('#aira').classList.add('bounce');
    clearTimeout(bubble.t); bubble.t = setTimeout(() => (b.hidden = true), ms);
  }
  V.on('severity', ({ aqi, cat }) => {
    const prev = mood;
    mood = cat ? cat.mood : 'none'; color = cat ? cat.color : '#3a78cf'; render();
    if (cat && prev !== mood) {
      const c = V.state.city, d = V.state.modelAqi?.dominant;
      bubble({
        joy: `Yay! ${c} air is Good (AQI ${aqi}). Perfect for a walk 🌿`,
        happy: `${c} is Satisfactory today (AQI ${aqi}). Mostly fine outside!`,
        neutral: `Hmm, ${c} is Moderate (AQI ${aqi})${d ? `, mostly ${d}` : ''}. Sensitive folks, go easy.`,
        worried: `Uh-oh, ${c} air is Poor (AQI ${aqi})${d ? ` — ${d} is the culprit` : ''}. Mask up outdoors!`,
        sad: `*cough cough* ${c} is Very Poor (AQI ${aqi}) 😷 Please limit time outside.`,
        masked: `Severe air in ${c} (AQI ${aqi})! Stay indoors if you can. Tap me for help.`,
      }[mood] || '');
    }
  });

  /* ---------- built-in conversation engine (uses the model's numbers) ---------- */
  const QUIZ = [
    { q: 'Which pollutant is small enough to enter your bloodstream through the lungs?', o: ['PM10', 'PM2.5', 'Pollen', 'Sand dust'], a: 1, why: 'PM2.5 particles are under 2.5 micrometres, about 30 times thinner than a hair, so they reach deep into the lungs and blood.' },
    { q: 'Ground-level ozone (O₃) is usually highest at…', o: ['Midnight', 'Early morning', 'Sunny afternoon', 'Rainy evening'], a: 2, why: 'Ozone forms when sunlight acts on NOx and VOCs, so it peaks on sunny afternoons.' },
    { q: 'On the Indian CPCB scale, an AQI of 250 is…', o: ['Satisfactory', 'Moderate', 'Poor', 'Severe'], a: 2, why: '201–300 is "Poor": breathing discomfort for most people on long exposure.' },
    { q: 'Which mask filters fine particles best?', o: ['Cloth mask', 'Surgical mask', 'N95 / FFP2', 'Scarf'], a: 2, why: 'A well-fitted N95/FFP2 filters about 95% of fine particles; cloth masks filter far less.' },
    { q: 'Why is north Indian air often worst in November?', o: ['Monsoon rain', 'Crop burning + cold still air', 'Sea breeze', 'Fewer vehicles'], a: 1, why: 'Stubble burning plus cold, calm air (temperature inversion) traps smoke near the ground.' },
    { q: 'Breathing 22 µg/m³ of PM2.5 for a day is roughly like smoking…', o: ['No cigarettes', '1 cigarette', '10 cigarettes', '1 pack'], a: 1, why: 'Berkeley Earth estimated ~22 µg/m³ PM2.5 for 24 hours ≈ 1 cigarette.' },
    { q: 'Main source of NO₂ in cities?', o: ['Trees', 'Vehicle exhaust', 'Ocean spray', 'Cooking salt'], a: 1, why: 'NO₂ comes mostly from fuel burning in vehicles and power plants.' },
    { q: 'Which helps indoor air most on a polluted day?', o: ['Open all windows', 'HEPA air purifier', 'Incense sticks', 'Room freshener'], a: 1, why: 'A HEPA purifier removes fine particles; incense and fresheners add pollution.' },
  ];
  const season = () => {
    const m = new Date().getMonth() + 1;
    if (m >= 10 || m <= 1) return 'In winter, cold still air traps pollution near the ground, and crop-residue and waste burning add smoke.';
    if (m <= 5) return 'In the dry pre-monsoon months, dust storms and strong sun (which makes ozone) drive pollution.';
    return 'During the monsoon, rain usually washes pollution out — high values point to local sources like traffic or industry.';
  };
  const band = () => V.state.modelAqi?.aqi ?? null;
  const opts = (list) => ({ opts: list });

  async function brain(text) {
    const t = text.toLowerCase(), s = V.state, a = s.modelAqi, m = s.model || {}, aqi = band(), cat = a?.cat;
    if (quiz) {
      const pick = /^[a-d]$/.test(t.trim()) ? 'abcd'.indexOf(t.trim()) : quiz.o.findIndex((o) => t.includes(o.toLowerCase()));
      if (pick >= 0) {
        const q = quiz; quiz = null;
        return { text: `${pick === q.a ? '🎉 **Correct!**' : `Not quite — it's **${q.o[q.a]}**.`} ${q.why}`, ...opts(['Another quiz question', 'Explain my AQI']) };
      }
    }
    if (/quiz|question|test me/.test(t)) {
      quiz = QUIZ[Math.floor(Math.random() * QUIZ.length)];
      return { text: `🎯 **Quiz time!** ${quiz.q}`, opts: quiz.o.map((o, i) => `${'ABCD'[i]}) ${o}`), quizOpts: true };
    }
    if (!a?.aqi) return { text: `I'm waiting for the model to predict ${s.city}. Press **Predict now** on the Overview, then ask me again!` };
    if (/^(hi|hello|hey|namaste|hii)\b/.test(t)) return { text: `Hi! 👋 ${s.city} today: **AQI ${aqi} (${cat.name})**, led by ${a.dominant}. What would you like to know?`, ...opts(['Is it safe to go out?', 'Why is it high?', 'Tomorrow?', 'Quiz me 🎯']) };
    if (/thank|thanks|thx|great|nice/.test(t)) return { text: 'Anytime! 💙 Breathe easy — I\'ll keep an eye on the air for you.', ...opts(['Tomorrow?', 'Cleanest cities today']) };
    const city = V.cities.find((c) => new RegExp(`\\b${c}\\b`, 'i').test(text) && c !== s.city);
    if (city && /compare|\bvs\b|versus|than|\bor\b/.test(t)) {
      const day = await V.modelDay(V.today()), o = day[city]?.aqi;
      if (o?.aqi != null) return { text: `**${s.city}**: AQI ${aqi} (${cat.name}) vs **${city}**: AQI ${o.aqi} (${o.cat.name}). ${o.aqi < aqi ? `${city} is cleaner by ${aqi - o.aqi} points.` : o.aqi > aqi ? `${s.city} is cleaner by ${o.aqi - aqi} points.` : 'Same level today!'}`, ...opts([`Show ${city}`, 'Cleanest cities today']) };
    }
    if (/tomorrow|forecast|week|next days|later/.test(t)) {
      const ser = await V.modelSeries(s.city, s.date || V.today()).catch(() => null);
      if (ser) {
        const next = ser.filter((d) => d.date > (s.date || V.today())).slice(0, 5);
        return { text: `📅 **Model outlook for ${s.city}:**\n${next.map((d) => `- ${new Date(d.date + 'T12:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric' })}: AQI ${d.aqi.aqi} (${d.aqi.cat?.name}), ${d.aqi.dominant}`).join('\n')}`, ...opts(['Best day to go out?', 'Is it safe to go out?']) };
      }
    }
    if (/best day/.test(t)) {
      const ser = await V.modelSeries(s.city).catch(() => []), best = ser.filter((d) => d.date >= V.today() && d.aqi.aqi != null).sort((x, y) => x.aqi.aqi - y.aqi.aqi)[0];
      if (best) return { text: `The cleanest day ahead is **${new Date(best.date + 'T12:00').toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'short' })}** with AQI ${best.aqi.aqi} (${best.aqi.cat.name}).` };
    }
    if (/clean|cleanest|travel|trip|visit|holiday/.test(t)) {
      const day = await V.modelDay(V.today()), top = Object.entries(day).filter(([, r]) => r.aqi.aqi != null).sort((x, y) => x[1].aqi.aqi - y[1].aqi.aqi).slice(0, 5);
      return { text: `🌿 **Cleanest cities today (model):**\n${top.map(([c, r]) => `- ${c}: AQI ${r.aqi.aqi} (${r.aqi.cat.name})`).join('\n')}\nOpen **Blog & Travel → Tourism** for more.`, ...opts([`Compare ${s.city} with ${top[0][0]}`]) };
    }
    const pol = V.POLL.find((p) => t.includes(p.toLowerCase().replace('.', '')) || t.includes(p.toLowerCase()) || (p === 'O3' && /ozone/.test(t)) || (p === 'CO' && /carbon monoxide/.test(t)));
    if (/run|jog|walk|exercise|outside|go out|outdoor|safe|play|cycle|gym/.test(t)) {
      const ok = aqi <= 100, mid = aqi <= 200;
      const when = a.dominant === 'O3' ? 'early morning or after sunset (ozone peaks in the afternoon)' : 'late morning to mid-afternoon (particles build up at night and in rush hours)';
      return { text: `${ok ? '✅ **Yes, go for it!**' : mid ? '🟡 **Okay, with care.**' : '🔴 **Better not today.**'} ${s.city} is AQI ${aqi} (${cat.name}).\n- ${cat.advice}\n- Best window: ${when}.${!ok ? '\n- Prefer an indoor workout, or keep it short and easy.' : ''}`, ...opts(['Which mask should I use?', 'Tips for kids and elderly']) };
    }
    if (/mask|n95|ffp2/.test(t)) return { text: aqi <= 100 ? `No mask needed for most people at AQI ${aqi}. People with asthma may still carry one.` : `At AQI ${aqi}, use a well-fitted **N95/FFP2** outdoors: nose clip pressed, no gaps at the sides. Cloth and surgical masks stop much less of the fine dust.` };
    if (/kid|child|baby|elder|old|senior|pregnan|asthma|copd|heart/.test(t)) return { text: `👨‍👩‍👧 **For sensitive groups at AQI ${aqi} (${cat.name}):**\n- ${aqi > 100 ? 'Keep outdoor play short and avoid busy roads.' : 'Outdoor play is fine — avoid traffic-heavy streets.'}\n- Keep inhalers and medicines handy.\n- Watch for cough, wheezing, chest tightness or tiredness.\n- ${aqi > 200 ? 'Run a HEPA purifier in the bedroom.' : 'Ventilate rooms when the air is cleaner.'}` };
    if (/indoor|home|purifier|plant|window|house/.test(t)) return { text: `🏠 **Indoor air tips (AQI ${aqi}):**\n- ${aqi > 150 ? 'Keep windows shut during peak hours' : 'Open windows for cross-ventilation in clean hours'}.\n- A HEPA purifier sized for your room helps most.\n- Avoid incense, mosquito coils and frying without the exhaust fan.\n- Wet-mop instead of sweeping so dust doesn't fly up.` };
    if (pol && /what|explain|mean|is/.test(t) && !/why|high|cause/.test(t)) {
      const v = m[pol]?.predicted_amount;
      return { text: `**${pol}**: ${V.POLL_INFO[pol].desc}.\nModel prediction for ${s.city}: **${V.fmt(v)} µg/m³**, CPCB sub-index ${V.subIndex(pol, v)}, ${V.fmt(v / V.POLL_INFO[pol].who, 1)}× the WHO guideline. Risk vs history: ${m[pol]?.pollution_risk}.` };
    }
    if (/why|cause|reason|high|bad|worse/.test(t)) {
      const p = pol || a.dominant, r = m[p] || {};
      return { text: `**Why ${p} is ${r.pollution_risk === 'High' ? 'high' : 'where it is'} in ${s.city}:**\n- ${p} comes from ${V.POLL_INFO[p].desc}.\n- Model: ${V.fmt(r.predicted_amount)} µg/m³, risk **${r.pollution_risk}** vs the city's history, trend **${r.pollution_trend}**${r.daily_change != null ? ` (${r.daily_change > 0 ? '+' : ''}${r.daily_change} vs yesterday)` : ''}.\n- ${season()}`, ...opts(['Is it safe to go out?', 'Tomorrow?']) };
    }
    if (/aqi|explain|index|score/.test(t)) {
      const subs = Object.entries(a.subs).sort((x, y) => y[1] - x[1]);
      return { text: `**AQI ${aqi} = ${cat.name}.** On India's CPCB scale each pollutant gets a sub-index (0–500); the AQI is the worst one.\n${subs.slice(0, 3).map(([p, v]) => `- ${p}: ${v}`).join('\n')}\nSo **${a.dominant}** sets today's AQI.`, ...opts([`What is ${a.dominant}?`, `Why is ${a.dominant} high?`]) };
    }
    if (/best time|when/.test(t)) return { text: a.dominant === 'O3' ? 'Ozone is the main pollutant, so go out **early morning (6–9 am)** or **after sunset**.' : 'Particles dominate, so the **late morning to afternoon** is usually cleanest; avoid early morning, late night and rush hours.' };
    return { text: `${s.city} is at **AQI ${aqi} (${cat.name})**, mostly ${a.dominant}. ${cat.advice}\nI can help with these 👇`, ...opts(['Is it safe to go out?', `Why is ${a.dominant} high?`, 'Tomorrow?', 'Cleanest cities today', 'Quiz me 🎯']) };
  }

  /* ---------- chat UI ---------- */
  const body = () => $('#chatBody');
  function add(role, html) {
    const m = document.createElement('div'); m.className = 'msg ' + role; m.innerHTML = html; body().appendChild(m);
    body().scrollTop = body().scrollHeight; return m;
  }
  function chips() {
    const s = V.state, d = s.modelAqi?.dominant || 'PM2.5', bad = (s.modelAqi?.aqi || 0) > 100;
    const list = [`Is it safe to go out in ${s.city}?`, `Why is ${d} high?`, bad ? 'Which mask should I use?' : 'Best time to go outside?', 'Tomorrow?', 'Explain my AQI', 'Tips for kids and elderly', 'Cleanest cities today', 'Quiz me 🎯', 'Indoor air tips'];
    $('#chatChips').innerHTML = list.map((t) => `<button type="button">${V.esc(t)}</button>`).join('');
  }
  $('#chatChips').addEventListener('click', (e) => { if (e.target.tagName === 'BUTTON') send(e.target.textContent); });
  body().addEventListener('click', (e) => {
    const b = e.target.closest('.opts button'); if (!b) return;
    const v = b.dataset.v; b.parentElement.querySelectorAll('button').forEach((x) => (x.disabled = true)); send(v);
  });

  const SYSTEM = () => `You are Aira, the warm, playful air-quality companion in the Vayura app (Indian air-quality forecasting project).
Mood: "${MOODS[mood]}". Reply in short paragraphs or 2-5 bullets, under 120 words. Ground every answer in the Vayura model's predictions below: name the pollutants and numbers that matter, health effects, and specific actions.
Vayura uses India's CPCB National AQI. Stay on air quality, pollution, health and clean-air travel; steer other topics back playfully. End with a short follow-up question.
${V.context()}`;

  async function send(text) {
    text = text.trim(); if (!text || busy) return;
    add('me', V.esc(text)); $('#chatText').value = '';
    const city = V.cities.find((c) => new RegExp(`\\b${c}\\b`, 'i').test(text));
    if (city && city !== V.state.city && /\b(show|switch|open|load|check|go to|how is|what about)\b/i.test(text)) {
      add('bot', `On it! Loading <b>${V.esc(city)}</b>… 🔄`); V.emit('setCity', city); await V.sleep(2500);
    }


const tabs = {
  map: /\bmap|dna|fingerprint/i,
  trends: /\btrend/i,
  blog: /\bnews|blog|touris/i,
  alerts: /\balerts?\b/i,
  lung: /\blung|exposure/i,
  govt: /\bgovt|government|solar|wildlife/i
};


    if (/\b(open|go to|take me to)\b/i.test(text)) { const tb = Object.keys(tabs).find((k) => tabs[k].test(text)); if (tb) { V.emit('tab', tb); add('bot', `Opened <b>${tb}</b> for you ✨`); return chips(); } }

    busy = true; const typing = add('bot', '<span class="typing"><span></span><span></span><span></span></span>');
    let reply;
    try {
      const local = quiz || /quiz|^[a-d]\)/i.test(text) || !V.hasKey() || V.geminiBlocked();
      if (!local) {
        try {
          const r = await V.gemini(text, { system: SYSTEM(), history, search: false, temperature: 0.8 });
          reply = { text: r.text };
          history.push({ role: 'user', parts: [{ text }] }, { role: 'model', parts: [{ text: r.text }] }); history = history.slice(-12);
        } catch { reply = null; }
      }
      if (!reply) reply = await brain(text.replace(/^[A-D]\)\s*/, (x) => x[0].toLowerCase()));
    } catch (e) { reply = { text: `Oops — ${e.message}` }; }
    await V.sleep(250);
    typing.innerHTML = V.md(reply.text) + (reply.opts ? `<div class="opts">${reply.opts.map((o) => `<button data-v="${V.esc(reply.quizOpts ? o[0].toLowerCase() : o)}">${V.esc(o)}</button>`).join('')}</div>` : '');
    if (speak && 'speechSynthesis' in window) { const u = new SpeechSynthesisUtterance(reply.text.replace(/[*#_[\]()]/g, '')); u.lang = 'en-IN'; speechSynthesis.cancel(); speechSynthesis.speak(u); }
    busy = false; body().scrollTop = body().scrollHeight; chips();
  }

  function open() {
    $('#chat').hidden = false; $('#airaBubble').hidden = true; chips();
    if (!body().children.length) {
      const a = V.state.modelAqi;
      add('bot', V.md(`Hi, I'm **Aira** 👋 I read your model's predictions so you know what you're breathing.\n${a?.aqi ? `Right now ${V.state.city} is at **AQI ${a.aqi} (${a.cat.name})**, led by ${a.dominant}.` : 'Pick a city on the Overview and I will read its air for you.'}\nTap a suggestion, ask anything, or say "show Delhi".`));
    }
    $('#chatText').focus();
  }
  $('#airaBtn').addEventListener('click', () => ($('#chat').hidden ? open() : ($('#chat').hidden = true)));
  $('#airaBubble').addEventListener('click', open);
  $('#chatClose').addEventListener('click', () => ($('#chat').hidden = true));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#chat').hidden) $('#chat').hidden = true; });
  $('#chatForm').addEventListener('submit', (e) => { e.preventDefault(); send($('#chatText').value); });
  $('#chatSpeak').addEventListener('click', (e) => { speak = !speak; e.currentTarget.textContent = speak ? '🔊' : '🔈'; V.toast(speak ? 'Aira will read replies aloud' : 'Voice replies off'); });
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  $('#chatMic').addEventListener('click', (e) => {
    if (!SR) return V.toast('Voice input is not supported in this browser', true);
    const btn = e.currentTarget, rec = new SR(); rec.lang = 'en-IN'; rec.interimResults = false;
    btn.classList.add('mic-on'); rec.onresult = (ev) => send(ev.results[0][0].transcript); rec.onend = () => btn.classList.remove('mic-on'); rec.start();
  });
  V.aira = { bubble, open, send };
  render();
  setTimeout(() => bubble("Hi! I'm Aira 🌬️ Tap me to chat about the air."), 2500);
})();
