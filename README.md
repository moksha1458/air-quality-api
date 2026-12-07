# Vayura · Air Quality Intelligence

Vayura predicts air pollution for 50 Indian cities with a trained forecasting model, converts the predictions to India's CPCB AQI, and turns them into a dashboard, maps, alerts, lung-health tools, a travel guide and a planning tool. Aira, a friendly animated assistant, explains everything.

```
vayura/
├── backend/                 FastAPI + forecasting model + MySQL (deploy on Render)
│   ├── main.py              API endpoints
│   ├── prediction.py        model inference (air_quality_models.pkl)
│   ├── models.py            database tables (SQLAlchemy)
│   ├── database.py          MySQL connection (reads DATABASE_URL)
│   ├── requirements.txt
│   └── .env.example         template for local secrets (copy to .env)
└── frontend/                static website (HTML/CSS/JS, no build step)
    ├── index.html, styles.css
    └── js/  core · aira · overview · map · trends · calculator · blog · alerts · lung · govt · app
```

## 1. Deploy the backend (Render)

1. Push the `backend/` folder to your GitHub repo (the one Render deploys).
2. On Render → your service → **Environment**, set:
   | Key | Value |
   |---|---|
   | `DATABASE_URL` | your Railway MySQL URL (`mysql+pymysql://USER:PASSWORD@HOST:PORT/DATABASE`) |
   | `ADMIN_API_KEY` | any long random string (protects edit/delete endpoints) |
   | `CORS_ORIGINS` | `*`, or your frontend's address, e.g. `https://vayura.netlify.app` |
3. Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. Check `https://<your-service>.onrender.com/health` → `"status": "healthy"`.

On startup the API creates any missing tables (`user_queries`, `user_alerts`) without touching existing data.

**Run locally instead:** `cd backend && cp .env.example .env` (fill it in) → `pip install -r requirements.txt` → `uvicorn main:app --env-file .env --reload`.

## 2. Run or host the frontend

- Local: `cd frontend && python -m http.server 5500` → open http://localhost:5500
- Hosting: upload the `frontend/` folder to Netlify, Vercel, GitHub Pages or a Render Static Site.
- In the app, **⚙ Settings → Model API URL** should be your Render URL (already set to `https://air-quality-api-x245.onrender.com`). Click **Test connections**.

## 3. Where every value comes from

| Data | Source |
|---|---|
| All predictions, AQI, colours, outlooks, map, fingerprints, alerts, lung score, travel ranking, planner scores | **Your model** via `/predict/preview`, `/predict/cached`, `/snapshot` |
| Values at any map point or typed place | Your model's 50 city predictions, distance-weighted to that point |
| Episode flags | Your model's thresholds (`/model/info`) against your dataset actuals (Calculator, Trends) or live readings (Trends only) |
| Live readings | **Trends section only**: Copernicus CAMS via Open-Meteo (no key) |
| News | Your backend's `/news` (Google News RSS, fetched server-side, no key, cached 30 min) |
| Place names ↔ coordinates | Open-Meteo geocoding / OpenStreetMap (names only, not pollution data) |
| Gemini (optional) | Only when you click: Aira's free-form answers, the Calculator's reported-value flag, extra travel ideas. Without a key, Aira uses her built-in answers from the model's numbers. |

## 4. Database (MySQL)

| Table | What's stored |
|---|---|
| `cities`, `pollutants` | lookup tables (seeded from the model) |
| `predictions` + `pollution_analysis`, `episode_detection`, `prediction_alerts` | each prediction with risk, trend, episode flag and explanation (1-to-1 children) |
| `user_queries` | every Overview / Map / Calculator input: page, city, coordinates, place, date, pollutant, linked prediction, model AQI |
| `user_alerts` | alerts users create in Lung Health |

Saving is duplicate-safe: the same city, date and pollutant is saved once and reused. To remove duplicates created by older versions, run once in Railway:
```sql
DELETE p FROM predictions p
JOIN predictions q ON q.city_id = p.city_id AND q.pollutant_id = p.pollutant_id
 AND q.prediction_date = p.prediction_date AND q.prediction_id < p.prediction_id;
```
(Child rows are removed automatically by `ON DELETE CASCADE`.)

## 5. API endpoints

`GET /health` · `GET /cities` · `GET /pollutants` · `GET /model/info` · `GET /forecast/coverage` · `POST /predict/preview` · `POST /predict` · `POST /predict/cached` · `GET /predictions/lookup` · `GET /snapshot` · `GET /history` · `GET/PUT/DELETE /history/{id}` (admin) · `GET /statistics` · `GET/POST /queries` · `DELETE /queries/{id}` (admin) · `GET/POST /user-alerts` · `PUT/DELETE /user-alerts/{id}` · `GET /news`

Interactive docs: `https://<your-service>.onrender.com/docs`

## 6. Features

- **Overview**: model AQI (CPCB), six pollutant predictions with risk and trend, the model's input parameters, a 7-day outlook, warm severity-tinted background, and pollutant particles whose density follows the predictions.
- **Aira**: animated assistant whose outfit colour, pose and face follow the AQI (waving when air is good, coughing when it's very poor, masked when severe). Suggestion chips, quick-reply buttons, quiz, city comparison, forecast, voice input and output, "show Delhi" / "open map" commands.
- **Map & DNA**: click anywhere for the model's prediction at that point, a unique animated fingerprint, DNA Match by cosine similarity (computed in the browser), and a −7/+7 day forecast.
- **Trends**: two-city comparison (model and live), plus model vs actual with flagged pollution episodes and anomalies.
- **Calculator**: saved to MySQL, or read back if already calculated, with the model's episode flag.
- **Blog & Travel**: place-specific news, awareness tips, and clean-air destinations ranked by the model for your travel date.
- **Alerts**: model-based alerts above your limit, with the reasons.
- **Lung Health**: exposure score from the places you visit and your hours there, an exposure-rate predictor, and personal alerts saved to MySQL.
- **Govt Planner**: suitability maps for wildlife, transport, business and solar, built from the model's predictions.
- **Light or dark mode** (🌙/☀️ in the header) and stakeholder views (Citizen, Traveller, Govt planner, Researcher).

## 7. Security

- No passwords or keys are stored in the code. The database URL lives only in Render's environment (or your local `.env`, which is git-ignored).
- The optional Gemini key is typed in the browser's Settings and stays in that browser.
- If a database password was ever shared publicly, change it in Railway and update `DATABASE_URL` on Render.
