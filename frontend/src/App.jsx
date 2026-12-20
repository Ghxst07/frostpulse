import { useEffect, useMemo, useState } from "react";
import {
  ComposedChart,
  LineChart,
  Line,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ReferenceLine,
  ReferenceArea,
} from "recharts";
import timelines from "./mock/risk_timelines2.json";
import "./App.css";


const API_URL = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
const MOCK_DEFAULT = import.meta.env.VITE_USE_MOCK === "true" || !API_URL;

async function getHistory(userId, useMock) {
  // --- sample data (safety net for the demo) ---
  if (useMock) {
    const days = timelines[userId];
    if (!days) throw new Error(`No sample data for ${userId}`);
    return days;
  }
  // --- real API: GET /history/{user_id}?days=45 ---
  const res = await fetch(`${API_URL}/history/${userId}?days=45`);
  if (!res.ok) throw new Error(`The API returned ${res.status}`);
  const data = await res.json();
  // the API returns { user_id, days: 45, count: 45, history: [...] }
  const list = Array.isArray(data) ? data : data.history;
  if (!Array.isArray(list) || !list.length) throw new Error("No scores yet for this person");
  return list;
}

async function getLatest(userId, useMock) {
  if (useMock) {
    const days = timelines[userId];
    if (!days) throw new Error(`No sample data for ${userId}`);
    return days[days.length - 1];
  }
  const res = await fetch(`${API_URL}/risk/${userId}`);
  if (!res.ok) throw new Error(`The API returned ${res.status}`);
  return res.json(); 
}

const USER_IDS = ["riya_25", "suresh_60", "anil_45", "meera_52"];

const THRESHOLDS = { elevated: 3, high: 6 };

const LEVELS = {
  Normal: { color: "#2F7D5B", on: "#FFFFFF" },
  Elevated: { color: "#E8912D", on: "#2A1600" },
  High: { color: "#C0392B", on: "#FFFFFF" },
  Calibrating: { color: "#6B7685", on: "#FFFFFF" },
};
const levelOf = (name) => LEVELS[name] ?? LEVELS.Calibrating;

const nameFromId = (id) => id.split("_")[0].replace(/^./, (c) => c.toUpperCase());
const ageFromId = (id) => id.split("_")[1];

function formatDay(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function ScoreTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="tip">
      <strong>{label}</strong>
      <div>
        {row.score == null
          ? "Still learning your normal pattern"
          : `${row.level}, score ${row.score.toFixed(1)}`}
      </div>
    </div>
  );
}

function Factors({ factors, level }) {
  if (!factors?.length) return null;
  const sorted = [...factors].sort((a, b) => b.contribution - a.contribution);
  const maxAbs = Math.max(...sorted.map((f) => Math.abs(f.contribution)), 0.01);

  return (
    <section className="panel">
      <h2>Why is my risk {level.toLowerCase()}</h2>
      <p className="hint">
        Orange pushed it up. green pulled it down.
      </p>
      <ul className="factors">
        {sorted.map((f) => {
          const calmer = f.contribution < 0;
          return (
            <li key={f.name} className={calmer ? "factor calm" : "factor"}>
              <div className="factor-text">
                <span className="factor-name">{f.name}</span>
                <span className="factor-detail">{f.detail}</span>
              </div>
              <div className="factor-bar" aria-hidden="true">
                <span style={{ width: `${(Math.abs(f.contribution) / maxAbs) * 100}%` }} />
              </div>
              <span className="factor-value">
                {calmer ? "" : "+"}
                {f.contribution.toFixed(1)}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* 4. The page                                                         */
/* ------------------------------------------------------------------ */
const DISCLAIMER = "This is wellness information, not medical advice.";

export default function App() {
  const [userId, setUserId] = useState(USER_IDS[0]);
  const [days, setDays] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [dayIndex, setDayIndex] = useState(0);
  const [useMock, setUseMock] = useState(MOCK_DEFAULT);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    setPlaying(false);
    getHistory(userId, useMock)
      .then((data) => {if (cancelled) return; setDays(data); setDayIndex((i) => (i === 0 ? data.length - 1 : Math.min(i, data.length - 1)));})
      .catch((e) => {
        if (cancelled) return;
        setError(e.message);
        setDays([]); // don't keep showing the previous person's data
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [userId, useMock]);

  // Live mode: check the small /risk route every 30 s and reload the history only if something changed
  useEffect(() => {
    if (useMock || !days.length) return;
    let stale = false;
    const id = setInterval(async () => {
      if (document.hidden) return;
      try {
        const newest = await getLatest(userId, false);
        const last = days[days.length - 1];
        if (stale) return;
        if (newest.date !== last.date || newest.updated_at !== last.updated_at) {
          const fresh = await getHistory(userId, false);
          if (stale) return;
          setDays(fresh);
          // if you were looking at the latest day, follow the new latest day
          setDayIndex((i) => (i >= days.length - 1 ? fresh.length - 1 : i));
        }
      } catch {
        /* ignore and try again on the next tick */
      }
    }, 30000);
    return () => {
      stale = true;
      clearInterval(id);
    };
  }, [userId, useMock, days]);

  // Flatten the data for the charts. score stays null while calibrating (no crash).
  const rows = useMemo(
    () =>
      days.map((d) => ({
        label: formatDay(d.date),
        tmean: d.env?.tmean ?? null,
        tmin: d.env?.tmin ?? null,
        pm25: d.env?.pm25 ?? null,
        score: d.score ?? null,
        level: d.level,
      })),
    [days]
  );

  // "Play the cold snap": step through the days one by one
  useEffect(() => {
    if (!playing) return;
    if (dayIndex >= days.length - 1) {
      setPlaying(false);
      return;
    }
    const id = setTimeout(() => setDayIndex((i) => i + 1), 800);
    return () => clearTimeout(id);
  }, [playing, dayIndex, days.length]);

  function togglePlay() {
    if (playing) return setPlaying(false);
    if (dayIndex >= days.length - 1) {
      // at the end: restart from the first scored day
      setDayIndex(Math.max(rows.findIndex((r) => r.level !== "Calibrating"), 0));
    }
    setPlaying(true);
  }

  const learningRows = rows.filter((r) => r.level === "Calibrating");
  const latest = days[dayIndex] ?? days[days.length - 1];
  const isLearning = latest ? latest.level === "Calibrating" || latest.score == null : false;
  const badge = latest ? levelOf(latest.level) : LEVELS.Calibrating;
  const learned = latest?.days_of_history ?? dayIndex;
  const needed = latest?.days_needed ?? 7;

  return (
    <div className="app">
      <header className="top">
        <div className="who">
          <p className="date">{latest? `${dayIndex === days.length - 1 ? "Latest data" : "Viewing"}, ${formatDay(latest.date)}`: "Loading"}</p>
          <h1>{nameFromId(userId)}</h1>
          <p className="age">Age {ageFromId(userId)}</p>
        </div>

        <div
          className="badge"
          style={{ "--level": badge.color, "--on-level": badge.on }}
          aria-live="polite"
        >
          <span className="badge-level">{latest ? latest.level : "…"}</span>
          <span className="badge-sub">
            {!latest
              ? ""
              : isLearning
              ? `${learned} of ${needed} days learned`
              : `Score ${latest.score.toFixed(1)}`}
          </span>
        </div>
      </header>

      {/* ---------- Person switcher ---------- */}
      <nav className="people" aria-label="Choose a person">
        {USER_IDS.map((id) => (
          <button
            key={id}
            type="button"
            className={id === userId ? "person active" : "person"}
            aria-pressed={id === userId}
            onClick={() => setUserId(id)}
          >
            {nameFromId(id)}
          </button>
        ))}
        <button
          type="button"
          className="person source"
          aria-pressed={useMock}
          onClick={() => setUseMock((m) => !m)}
        >
          Data: {useMock ? "sample" : "live"}
        </button>
      </nav>

      {error && (<p className="error" role="alert">Could not load the data: {error}</p>)}
      {loading && !error && <p className="status">Loading…</p>}
      {!loading && !error && latest && (
        <>
          <section className="panel daypicker">
            <label htmlFor="day">
              Explore History: <strong>{formatDay(latest.date)}</strong> ({latest.level})
            </label>
            <input
              id="day"
              type="range"
              min={0}
              max={days.length - 1}
              value={dayIndex}
              onChange={(e) => {setPlaying(false);setDayIndex(Number(e.target.value));}}
            />
            <button type="button" className="person active" onClick={togglePlay}>
              {playing ? "Pause" : "Play it through"}
            </button>
            <button
              type="button"
              className="person"
              onClick={() => {
                setPlaying(false);
                setDayIndex(days.length - 1);
              }}
            >
              Latest Reading
            </button>
          </section>

          <p className="explain">
            {isLearning
              ? `Still learning your normal pattern (${learned} of ${needed} days).`
              : latest.explanation}
          </p>

          {/* ---------- Factors (hidden while calibrating) ---------- */}
          <Factors factors={latest.factors} level={latest.level} />

          {/* ---------- Charts ---------- */}
          <section className="panel">
            <h2>Weather and smog</h2>
            <p className="hint">Temperature falls, smog rises.</p>
            <div className="chart">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={rows} syncId="timeline" margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="#DCE3EA" vertical={false} />
                  <XAxis dataKey="label" interval="preserveStartEnd" tick={{ fontSize: 12 }} />
                  <YAxis
                    yAxisId="temp"
                    width={48}
                    tick={{ fontSize: 12 }}
                    unit="°"
                    domain={["auto", "auto"]}
                  />
                  <YAxis
                    yAxisId="pm"
                    orientation="right"
                    width={48}
                    tick={{ fontSize: 12 }}
                    domain={[0, "auto"]}
                  />
                  <Tooltip />
                  <Legend verticalAlign="top" height={30} />
                  <Area
                    yAxisId="pm"
                    dataKey="pm25"
                    name="PM2.5 smog (µg/m³, right axis)"
                    stroke="#8A6D4B"
                    fill="#8A6D4B"
                    fillOpacity={0.18}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="temp"
                    dataKey="tmean"
                    name="Average temperature (°C, left axis)"
                    stroke="#2A6FB0"
                    strokeWidth={2.5}
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="temp"
                    dataKey="tmin"
                    name="Overnight low (°C)"
                    stroke="#2A6FB0"
                    strokeDasharray="5 4"
                    strokeWidth={1.5}
                    dot={false}
                    isAnimationActive={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="panel">
            <h2>Winter strain over time</h2>
            <p className="hint">
              Above {THRESHOLDS.elevated} is elevated. Above {THRESHOLDS.high} is high.
            </p>
            <div className="chart">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={rows} syncId="timeline" margin={{ top: 8, right: 56, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="#DCE3EA" vertical={false} />

                  {/* colored bands behind the line */}
                  <ReferenceArea y1={0} y2={THRESHOLDS.elevated} fill={LEVELS.Normal.color} fillOpacity={0.08} ifOverflow="hidden" />
                  <ReferenceArea y1={THRESHOLDS.elevated} y2={THRESHOLDS.high} fill={LEVELS.Elevated.color} fillOpacity={0.12} ifOverflow="hidden" />
                  <ReferenceArea y1={THRESHOLDS.high} y2={100} fill={LEVELS.High.color} fillOpacity={0.08} ifOverflow="hidden" />

                  {/* grey block while the app is still learning */}
                  {learningRows.length > 0 && (
                    <ReferenceArea
                      x1={learningRows[0].label}
                      x2={learningRows[learningRows.length - 1].label}
                      fill={LEVELS.Calibrating.color}
                      fillOpacity={0.14}
                      label={{ value: "Learning", position: "insideTop", fontSize: 12, fill: "#4B5563" }}
                    />
                  )}

                  <XAxis dataKey="label" interval={4} tick={{ fontSize: 12 }} />
                  <YAxis
                    width={48}
                    tick={{ fontSize: 12 }}
                    domain={[0, (max) => Math.max(8, Math.ceil(max))]}
                    allowDecimals={false}
                  />

                  {/* the two required threshold lines */}
                  <ReferenceLine
                    y={THRESHOLDS.elevated}
                    stroke={LEVELS.Elevated.color}
                    strokeDasharray="6 4"
                    strokeWidth={2}
                    label={{ value: `Elevated ${THRESHOLDS.elevated}`, position: "right", fontSize: 12, fill: "#9A5A00" }}
                  />
                  <ReferenceLine
                    y={THRESHOLDS.high}
                    stroke={LEVELS.High.color}
                    strokeDasharray="6 4"
                    strokeWidth={2}
                    label={{ value: `High ${THRESHOLDS.high}`, position: "right", fontSize: 12, fill: LEVELS.High.color }}
                  />
                  {rows[dayIndex] && (
                    <ReferenceLine x={rows[dayIndex].label} stroke="#10243A" strokeWidth={2} />
                  )}
                  <Tooltip content={<ScoreTooltip />} />
                  <Line
                    dataKey="score"
                    name="Score"
                    stroke="#10243A"
                    strokeWidth={2.5}
                    connectNulls={false}
                    isAnimationActive={false}
                    activeDot={{ r: 6 }}
                    dot={(p) =>
                      p.payload.score == null ? (
                        <g key={p.index} />
                      ) : (
                        <circle
                          key={p.index}
                          cx={p.cx}
                          cy={p.cy}
                          r={4}
                          fill={levelOf(p.payload.level).color}
                          stroke="#fff"
                          strokeWidth={1.5}
                        />
                      )
                    }
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>

          

          <p className="foot">{DISCLAIMER}</p>
        </>
      )}
    </div>
  );
}