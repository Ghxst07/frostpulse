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

const USER_IDS = ["riya_25", "suresh_60", "anil_45", "meera_52"];

const AUTH_URLS = {
  login: import.meta.env.VITE_LOGIN_URL || `${API_URL}/auth/login`,
  signup: import.meta.env.VITE_SIGNUP_URL || `${API_URL}/auth/signup`,
};

const makeUserId = (name, age) => {
  const base = name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "user";
  return `${base}_${age}`.slice(0, 50);
};

// True if the login token has passed its expiry time (tokens last 24 hours)
const tokenExpired = (token) => {
  try {
    const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const { exp } = JSON.parse(atob(part));
    return typeof exp === "number" && exp * 1000 < Date.now();
  } catch {
    return false; // not a readable token (for example the sample-mode one): let the API decide
  }
};


/* ---------- auth helpers ---------- */
const SESSION_KEY = "winter_session"; // { token, user_id }
const loadSession = () => {
  try {
    const s = JSON.parse(localStorage.getItem(SESSION_KEY));
    return s?.token && !tokenExpired(s.token) ? s : null; // an expired token means: show the login page
  } catch { return null; }
};
const authHeaders = () => {
  const s = loadSession();
  return s?.token ? { Authorization: `Bearer ${s.token}` } : {};
};

// Sample-mode "backend": demo users + signups kept in localStorage
function mockAuth(path, body) {
  const users = JSON.parse(localStorage.getItem("mock_users") || "{}");
  const demo = Object.fromEntries(USER_IDS.map((id) => [id, "demo123"]));
  if (path === "/auth/signup") {
    if (users[body.user_id] || demo[body.user_id]) throw new Error("That username is already taken");
    users[body.user_id] = body.password;
    localStorage.setItem("mock_users", JSON.stringify(users));
    return { token: "mock-token", user_id: body.user_id };
  }
  const pw = users[body.user_id] ?? demo[body.user_id];
  if (pw === undefined || pw !== body.password) throw new Error("Wrong username or password");
  return { token: "mock-token", user_id: body.user_id };
}

// kind is "login" or "signup"
async function authRequest(kind, body, useMock) {
  if (useMock) return mockAuth(kind === "signup" ? "/auth/signup" : "/auth/login", body);
  let res;
  try {
    res = await fetch(AUTH_URLS[kind], {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Cannot reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 404) throw new Error(`The ${kind} service was not found at ${AUTH_URLS[kind]}. Ask the backend team for the right URL.`);
  if (!res.ok) throw new Error(data.message || data.error || `The server returned ${res.status}`);
  if (!data.token) throw new Error("The server did not send a login token");
  return data; // { token, user_id }
}

// GET with the login token attached
async function apiGet(path) {
  let res;
  try {
    res = await fetch(`${API_URL}${path}`, { headers: authHeaders() });
  } catch {
    throw new Error("Cannot reach the API. Check your connection.");
  }
  if (res.status === 401) {
    const e = new Error("Your session expired. Please log in again.");
    e.status = 401;
    throw e;
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.message || data.error || `The API returned ${res.status}`);
  }
  return res.json();
}

async function getHistory(userId, useMock) {
  if (useMock) {
    // new signups have no sample data, so show the first demo timeline
    const days = timelines[userId] ?? timelines[USER_IDS[0]];
    if (!days) throw new Error(`No sample data for ${userId}`);
    return days;
  }
  const data = await apiGet(`/history/${userId}?days=45`);
  const list = Array.isArray(data) ? data : data.history;
  if (!Array.isArray(list) || !list.length) throw new Error("No scores yet for this person");
  return list;
}

async function getLatest(userId, useMock) {
  if (useMock) {
    const days = timelines[userId] ?? timelines[USER_IDS[0]];
    if (!days) throw new Error(`No sample data for ${userId}`);
    return days[days.length - 1];
  }
  return apiGet(`/risk/${userId}`);
}

const THRESHOLDS = { elevated: 3, high: 6 };

const LEVELS = {
  Normal: { color: "#2F7D5B", on: "#FFFFFF" },
  Elevated: { color: "#E8912D", on: "#2A1600" },
  High: { color: "#C0392B", on: "#FFFFFF" },
  Calibrating: { color: "#6B7685", on: "#FFFFFF" },
};
const levelOf = (name) => LEVELS[name] ?? LEVELS.Calibrating;

const nameFromId = (id) =>
  id.replace(/_\d+$/, "").split("_").map((w) => w.replace(/^./, (c) => c.toUpperCase())).join(" ");
const ageFromId = (id) => id.match(/_(\d+)$/)?.[1] ?? "";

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

function AuthPage({ onAuth }) {
  const [mode, setMode] = useState("login");
  const [name, setName] = useState("");
  const [age, setAge] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const signup = mode === "signup";

  async function submit(e) {
    e.preventDefault();
    setError("");
    setInfo("");
    setBusy(true);
    try {
      if (signup) {
        // username convention matches the data: "riya_25" = name_age
        const user_id = makeUserId(name, age);
        await authRequest("signup", { user_id, name: name.trim(), age: Number(age), password }, MOCK_DEFAULT);
        // account created: go to the login page with the username filled in
        setMode("login");
        setUsername(user_id);
        setPassword("");
        setName("");
        setAge("");
        setInfo(`Account created. Your username is ${user_id}. Log in to continue.`);
      } else {
        const user_id = username.trim().toLowerCase();
        const data = await authRequest("login", { user_id, password }, MOCK_DEFAULT);
        onAuth({ token: data.token, user_id: data.user_id ?? user_id });
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="app auth">
      <h1>Frost Pulse</h1>
      <p className="hint">{signup ? "Create your account" : "Log in to see your risk"}</p>
      <form className="auth-form" onSubmit={submit}>
        {info && <p className="success" role="status">{info}</p>}
        {signup ? (
          <>
            <label>Name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
            <label>Age<input type="number" min="18" max="120" step="1" value={age} onChange={(e) => setAge(e.target.value)} required /></label>
          </>
        ) : (
          <label>Username<input value={username} onChange={(e) => setUsername(e.target.value)} required /></label>
        )}
        {signup && name.trim() && age && (
          <p className="hint">Your username will be <strong>{makeUserId(name, age)}</strong>. You will need it to log in.</p>
        )}
        <label>Password<input type="password" minLength={signup ? 8 : undefined} maxLength={72} value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        {signup && <p className="hint">At least 8 characters.</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" className="person active" disabled={busy}>
          {busy ? "Please wait…" : signup ? "Sign up" : "Log in"}
        </button>
      </form>
      <button type="button" className="link" onClick={() => { setError(""); setInfo(""); setMode(signup ? "login" : "signup"); }}>
        {signup ? "Already have an account? Log in" : "New here? Sign up"}
      </button>
      {MOCK_DEFAULT && !signup && <p className="foot">Sample mode: try riya_25 / demo123</p>}
    </div>
  );
}
/* ------------------------------------------------------------------ */
/* 4. The page                                                         */
/* ------------------------------------------------------------------ */
const DISCLAIMER = "This is wellness information, not medical advice.";

function Dashboard({ session, onLogout }) {
  const userId = session.user_id;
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
        if (e.status === 401) return onLogout();
        setError(e.message);
        setDays([]);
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
      } catch(e) {
        if (e.status === 401) onLogout(); // the 24-hour login ran out
        /* any other error: ignore and try again on the next tick */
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

      <nav className="people" aria-label="Account">
        <button
          type="button"
          className="person"
          aria-pressed={useMock}
          onClick={() => setUseMock((m) => !m)}
        >
          Data: {useMock ? "sample" : "live"}
        </button>
        <button type="button" className="person source" onClick={onLogout}>
          Log out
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

export default function App() {
  const [session, setSession] = useState(loadSession);

  function handleAuth(s) {
    localStorage.setItem(SESSION_KEY, JSON.stringify(s));
    setSession(s);
  }
  function logout() {
    localStorage.removeItem(SESSION_KEY);
    setSession(null);
  }

  return session ? <Dashboard session={session} onLogout={logout} /> : <AuthPage onAuth={handleAuth} />;
}