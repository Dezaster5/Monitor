import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AuthRequiredError, fetchDashboard, fetchSession, login } from "./api";
import { buildScreen, hhmm, shortParkNames, trackChanges, PAGE_MS, HOT_PAGE_MS } from "./lib/model";
import { keepScreenAwake } from "./lib/keepAwake";

/*
 * Экран рисуется на сцене 1920×1080 и масштабируется под то, что отдаёт телевизор:
 * у одной и той же 1080p-панели браузер может видеть 1920, 1366 или 1280 px.
 */
const W = 1920;
const H = 1080;
const CURSOR_IDLE_MS = 5000;
const REPEAT_CHIME_MS = 2 * 60 * 1000;
const REQUEST_TIMEOUT_MS = 15000;
const SEEN_KEY = "monitor.seen";
const WEEKDAYS = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"];
const MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];

const params = new URLSearchParams(window.location.search);
const DEMO = import.meta.env.DEV ? params.get("demo") : null;

function holidayEnabled(now) {
  if (params.get("holiday") === "off") return false;
  if (params.get("holiday") === "on") return true;
  // Праздничный сезон по времени Казахстана.
  const date = new Date(now + 5 * 60 * 60 * 1000);
  return (date.getUTCMonth() === 11 && date.getUTCDate() >= 15)
    || (date.getUTCMonth() === 0 && date.getUTCDate() <= 14);
}

const GARLAND_COLORS = ["gold", "red", "green", "ice"];

function HolidayDecorations() {
  return (
    <div className="holiday-decoration" aria-hidden="true">
      <div className="holiday-garland">
        {Array.from({ length: 44 }, (_, i) => (
          <span key={i}
            className={`holiday-bulb ${GARLAND_COLORS[i % GARLAND_COLORS.length]}`}
            style={{ "--drop": `${Math.round(Math.sin((i % 11) * Math.PI / 10) * 12)}px` }}
          />
        ))}
      </div>
      <span className="holiday-snowflake left top-corner">❄</span>
      <span className="holiday-snowflake right top-corner">❄</span>
      <span className="holiday-snowflake left bottom-corner">✦</span>
      <span className="holiday-snowflake right bottom-corner">✦</span>
      <div className="holiday-footer">С Новым годом!</div>
    </div>
  );
}

function readPreference(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function savePreference(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Некоторые браузеры ТВ отключают хранилище. Экран работает и без него.
  }
}

function initialTheme() {
  const t = params.get("theme");
  if (t === "light" || t === "dark") {
    return t;
  }
  return readPreference("monitor.theme") === "light" ? "light" : "dark";
}

function useStageScale() {
  const measure = () => Math.min(window.innerWidth / W, window.innerHeight / H);
  const [scale, setScale] = useState(measure);
  useEffect(() => {
    const on = () => setScale(measure());
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return scale;
}

/* Курсор прячется, если мышью не пользуются: забытая мышь не оставит стрелку посреди экрана. */
function useIdleCursor(on) {
  useEffect(() => {
    if (!on) return undefined;
    let timer = 0;
    const wake = () => {
      document.documentElement.classList.remove("idle");
      window.clearTimeout(timer);
      timer = window.setTimeout(() => document.documentElement.classList.add("idle"), CURSOR_IDLE_MS);
    };
    wake();
    const events = ["mousemove", "mousedown", "keydown"];
    events.forEach((e) => window.addEventListener(e, wake));
    return () => {
      window.clearTimeout(timer);
      events.forEach((e) => window.removeEventListener(e, wake));
      document.documentElement.classList.remove("idle");
    };
  }, [on]);
}

// Звон при новом сбое. Браузер разрешает звук только после первого нажатия на экран или пульт,
// поэтому звук «просыпается» на первом действии; в киоске Chrome можно включить флаг autoplay.
let audio = null;
function wakeAudio() {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    if (audio.state === "suspended") audio.resume().catch(() => {});
  } catch {
    audio = null;
  }
}
function chime() {
  wakeAudio();
  if (!audio || audio.state !== "running") return;
  const out = audio.createDynamicsCompressor();
  out.connect(audio.destination);
  const t0 = audio.currentTime + 0.03;
  // «Тревога»: низкий и высокий тон по очереди, четыре раза
  const beep = (f, t) => {
    const o = audio.createOscillator();
    const g = audio.createGain();
    o.type = "triangle";
    o.frequency.value = f;
    o.connect(g);
    g.connect(out);
    g.gain.setValueAtTime(0.0001, t0 + t);
    g.gain.linearRampToValueAtTime(0.6, t0 + t + 0.02);
    g.gain.setValueAtTime(0.6, t0 + t + 0.25);
    g.gain.linearRampToValueAtTime(0.0001, t0 + t + 0.28);
    o.start(t0 + t);
    o.stop(t0 + t + 0.33);
  };
  [0, 0.6, 1.2, 1.8].forEach((r) => {
    beep(740, r);
    beep(988, r + 0.3);
  });
  window.setTimeout(() => out.disconnect(), 2600);
}

function readSeen() {
  try {
    return JSON.parse(readPreference(SEEN_KEY)) || {};
  } catch {
    return {};
  }
}

export default function App() {
  const [auth, setAuth] = useState(DEMO ? "authed" : "checking");
  const [dash, setDash] = useState(null);
  const [lastOk, setLastOk] = useState(null);
  const [failed, setFailed] = useState(false);
  const [sessionFailed, setSessionFailed] = useState(false);
  const [changes, setChanges] = useState(readSeen);
  const [now, setNow] = useState(Date.now());
  const [theme, setTheme] = useState(initialTheme);
  const toggleTheme = () => setTheme((t) => t === "dark" ? "light" : "dark");
  useEffect(() => savePreference("monitor.theme", theme), [theme]);
  const scale = useStageScale();
  // на входе курсор не прячем: на ТВ им попадают в поля
  useIdleCursor(auth === "authed");

  useEffect(() => {
    const events = ["pointerdown", "keydown"];
    events.forEach((e) => window.addEventListener(e, wakeAudio, { once: true }));
  }, []);

  const interval = (dash?.refresh_interval_seconds || 45) * 1000;

  useEffect(() => {
    if (DEMO) {
      import("./demo.js").then(({ demoPayload }) => {
        const { payload, offline } = demoPayload(DEMO);
        setDash(payload);
        setLastOk(new Date(Date.now() - (offline ? 3 * 60000 : 0)));
        setFailed(offline);
        // в демо всё, что со сбоем, показываем как новое
        setChanges(Object.fromEntries(payload.services.filter((s) => s.status === "down").map((s) => [s.service_id, { status: "down", since: Date.now() }])));
      });
      return;
    }
    if (auth === "anon") return undefined;
    let alive = true;
    let pending;
    async function load() {
      if (pending) return;
      pending = new AbortController();
      const timeout = window.setTimeout(() => pending.abort(), REQUEST_TIMEOUT_MS);
      try {
        if (auth === "checking") {
          const session = await fetchSession(pending.signal);
          if (!alive) return;
          setSessionFailed(false);
          setAuth(session.authenticated ? "authed" : "anon");
          return;
        }
        const payload = await fetchDashboard(pending.signal);
        if (!alive) return;
        setDash(payload);
        setLastOk(new Date());
        setFailed(false);
      } catch (error) {
        if (!alive) return;
        if (error instanceof AuthRequiredError) {
          setDash(null);
          setLastOk(null);
          setFailed(false);
          setAuth("anon");
        } else if (auth === "checking") {
          setSessionFailed(true);
        } else setFailed(true);
      } finally {
        window.clearTimeout(timeout);
        pending = null;
      }
    }
    load();
    const timer = window.setInterval(load, interval);
    return () => {
      alive = false;
      window.clearInterval(timer);
      pending?.abort();
    };
  }, [auth, interval]);

  // минутный тик: метка «новое» гаснет, а «нет связи» включается и без нового ответа
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30000);
    return () => window.clearInterval(timer);
  }, []);

  const offline = failed || (!DEMO && !!lastOk && now - lastOk.getTime() > 3 * interval);

  // Сигнал один на весь экран, даже если одновременно недоступны несколько сервисов.
  const connectionLost = !DEMO && auth === "authed" && offline;
  useEffect(() => {
    if (connectionLost) chime();
  }, [connectionLost]);

  useEffect(() => {
    if (DEMO || !dash) return;
    const statuses = dash.services.map((s) => ({ id: s.service_id, status: { working: "ok" }[s.status] || s.status }));
    const { map, newlyDown } = trackChanges(readSeen(), statuses, Date.now());
    savePreference(SEEN_KEY, JSON.stringify(map));
    setChanges(map);
    if (newlyDown) chime();
  }, [dash]);

  // пока есть сбой, звук повторяется каждые 2 минуты; новый сбой начинает отсчёт заново
  const downKey = connectionLost ? "offline" : !dash || DEMO ? "" :
    dash.services.filter((s) => s.status === "down").map((s) => s.service_id).join(",");
  useEffect(() => {
    if (!downKey) return undefined;
    const timer = window.setInterval(chime, REPEAT_CHIME_MS);
    return () => window.clearInterval(timer);
  }, [downKey]);

  useEffect(keepScreenAwake, []);

  const screen = useMemo(
    () => (dash ? buildScreen(dash.services, { changes, now, offline, lastOk }) : null),
    [dash, changes, now, offline, lastOk],
  );

  if (auth !== "authed") return <LoginScreen theme={theme} checking={auth === "checking"} sessionFailed={sessionFailed} onLoggedIn={() => setAuth("authed")} />;

  return (
    <div className={`viewport th-${theme}`}>
      <div className={`stage ${holidayEnabled(now) ? "festive" : ""}`} style={{ transform: `translate(-50%, -50%) scale(${scale})` }}>
        {holidayEnabled(now) && <HolidayDecorations />}
        {screen?.pages.length ? <Screen screen={screen} dateLabels={dash.date_labels || []} offline={offline} theme={theme} onTheme={toggleTheme} /> : (
          <Loading title={screen?.top.title || (offline ? "Нет связи с сервером" : "Загружаем данные")} />
        )}
        <EventTicker events={dash?.events || []} lastOk={lastOk} offline={offline} />
      </div>
    </div>
  );
}

function Loading({ title }) {
  return (
    <div className="screen">
      <header className="top">
        <div className="top-l"><span className="dot nd" style={{ width: 34, height: 34 }} /><div className="top-title">{title}</div></div>
        <Clock />
      </header>
    </div>
  );
}

function Screen({ screen, dateLabels, offline, theme, onTheme }) {
  const [page, setPage] = useState(0);
  const [fading, setFading] = useState(false);
  const pages = screen.pages;
  const current = page % pages.length;
  const hot = pages[current].some((s) => s.status !== "ok");

  // новый сбой: листание с первого экрана
  useEffect(() => setPage(0), [screen.alertKey]);

  // стрелки на пульте или клавиатуре листают вручную
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "ArrowRight") setPage((p) => p + 1);
      if (e.key === "ArrowLeft") setPage((p) => p + pages.length - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pages.length]);

  useEffect(() => {
    if (screen.emergency || pages.length < 2) return undefined;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let flip = 0;
    const timer = window.setTimeout(() => {
      if (reduce) return setPage((p) => p + 1);
      setFading(true);
      flip = window.setTimeout(() => {
        setPage((p) => p + 1);
        setFading(false);
      }, 190);
    }, hot ? HOT_PAGE_MS : PAGE_MS);
    return () => {
      window.clearTimeout(timer);
      window.clearTimeout(flip);
    };
  }, [page, hot, screen.emergency, pages.length]);

  // только число месяца: «сб 12» не помещается в узкие столбцы
  const days = dateLabels.map((d, i) => (i === dateLabels.length - 1 ? "сегодня" : dayLabel(d).split(" ").pop()));
  const shown = new Set(pages[current].map((s) => s.id));

  return (
    <div className="screen">
      <header className={`top ${screen.top.tone}`}>
        <div className="top-l">
          <span className={`dot ${screen.top.tone === "down" ? "white" : screen.top.tone === "off" ? "nd" : screen.top.tone}`} style={{ width: 34, height: 34 }} />
          <div className="top-text">
            <div className="top-title">{screen.top.title}</div>
            <div className="top-sub">{screen.top.sub}</div>
          </div>
        </div>
        <Clock />
      </header>

      <div className={`body ${offline ? "stale" : ""}`}>
        {screen.emergency ? (
          <section className="em" style={{ gridTemplateColumns: `repeat(${screen.cols}, minmax(0, 1fr))` }}>
            {screen.cards.map((c) => <EmergencyCard key={c.id} card={c} wide={screen.wide} />)}
          </section>
        ) : (
          <section className={`panels ${fading ? "fade" : ""}`}>
            {pages[current].map((s) => (
              <Panel key={s.id} s={s} days={days} single={pages[current].length === 1} />
            ))}
          </section>
        )}
      </div>

      <nav className="nav">
        {(screen.emergency ? screen.seq : pages.flat()).map((s) => (
          <span key={s.id} className={`nv ${!screen.emergency && shown.has(s.id) ? "on" : ""}`}>
            <span className={`dot ${s.status}`} />
            {s.short}
          </span>
        ))}
        <span className="nav-page">{screen.emergency ? "листание на паузе" : `${current + 1} / ${pages.length}`}</span>
        {/* кнопки видны, пока двигают мышью; с пульта листают стрелками */}
        <span className="ctl">
          {screen.emergency ? null : (
            <>
              <button type="button" aria-label="Предыдущий экран" onClick={() => setPage((p) => p + pages.length - 1)}><Icon d="M15 6l-6 6 6 6" /></button>
              <button type="button" aria-label="Следующий экран" onClick={() => setPage((p) => p + 1)}><Icon d="M9 6l6 6-6 6" /></button>
            </>
          )}
          <button type="button" aria-label={theme === "dark" ? "Светлая тема" : "Тёмная тема"} onClick={onTheme}>
            {theme === "dark"
              ? <Icon d="M12 4v2M12 18v2M4 12h2M18 12h2M6.3 6.3l1.4 1.4M16.3 16.3l1.4 1.4M6.3 17.7l1.4-1.4M16.3 7.7l1.4-1.4M12 8a4 4 0 100 8 4 4 0 000-8z" />
              : <Icon d="M20 14.5A8 8 0 019.5 4 8 8 0 1020 14.5z" />}
          </button>
        </span>
      </nav>
    </div>
  );
}

function Icon({ d }) {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

/* Часы отдельно: раз в секунду перерисовываются только они, а не весь экран. */
function Clock() {
  const [t, setT] = useState(new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setT(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return (
    <div className="clock">
      <div className="clock-time">{hhmm(t)}<span className="clock-seconds">:{String(t.getSeconds()).padStart(2, "0")}</span></div>
      <div className="clock-date">{`${WEEKDAYS[t.getDay()]}, ${t.getDate()} ${MONTHS[t.getMonth()]}`}</div>
    </div>
  );
}

function EventTicker({ events, lastOk, offline }) {
  const recent = events.slice(0, 8);
  const items = recent.length ? recent : [{
    lvl: offline ? "down" : "ok",
    svc: offline ? "Нет связи с сервером" : "Мониторинг",
    txt: lastOk ? `Обновлено в ${hhmm(lastOk)}` : "Ожидаем данные",
  }];
  const repeated = Array.from({ length: Math.ceil(4 / items.length) }, () => items).flat();
  return (
    <footer className="event-ticker">
      <span className={`ticker-label ${offline ? "offline" : ""}`}><span className="freshdot" />События</span>
      <div className="ticker-window">
        <div className="ticker-track">
          {[0, 1].map((copy) => (
            <div className="ticker-group" key={copy} aria-hidden={copy === 1 ? true : undefined}>
              {repeated.map((event, index) => (
                <span className="ticker-event" key={index} aria-hidden={index >= items.length ? true : undefined}>
                  <span className={`dot ${event.lvl}`} />
                  <b>{shortParkNames(event.svc)}</b>
                  <span>{shortParkNames(event.txt)}</span>
                </span>
              ))}
            </div>
          ))}
        </div>
      </div>
    </footer>
  );
}

function dayLabel(iso) {
  const d = new Date(iso + "T00:00:00");
  return ["вс", "пн", "вт", "ср", "чт", "пт", "сб"][d.getDay()] + " " + d.getDate();
}

function Issues({ issues, size }) {
  if (!issues.length) return null;
  return (
    <div className="issues" style={{ fontSize: size }}>
      {issues.map((i, k) => (
        <div key={k} className={`iss ${i.tone}`}>
          <span>{i.park ? <b>{i.park}: </b> : null}{i.text}</span>
        </div>
      ))}
    </div>
  );
}

function Panel({ s, days, single }) {
  const nStats = s.stats.length;
  const dense = s.issues.length >= 3 || (s.isNew && s.issues.length >= 2);
  return (
    <article className={`pn ${s.status}`} style={single ? { gridColumn: "1 / span 2" } : undefined}>
      <div className="ph">
        <span className={`dot ${s.status}`} style={{ width: 24, height: 24 }} />
        <div className="pname">{s.name}</div>
        <span className="grow" />
        <span className={`pnum ${s.n.length > 9 ? "long" : ""}`}>{s.n}</span>
        {/* у пары подпись «вход/выход» уже есть в шапке таблицы */}
        {s.pairTable ? null : (
          <span className="punit">
            {s.unit}
            {s.secondary && <span className="psecondary">{s.secondary.label} · {s.secondary.value}</span>}
          </span>
        )}
      </div>
      {s.isNew || s.because ? (
        <div className="psub">
          {s.isNew ? <span className="new">новое</span> : null}
          {s.because ? <span className="because">{s.because}</span> : null}
        </div>
      ) : null}

      {s.kind === "park" ? (
        s.rows.length ? (
          <div className={`tb-wrap ${s.pairTable ? "pair" : ""} ${s.rows.length > 8 ? "rows-many" : ""}`} style={{ "--row": dense ? "44px" : "54px", "--hist": Math.max(days.length - 1, 1) }}>
            <div className="tb th">
              <div>Парк · {s.pairTable ? s.unit.split("/")[0] : s.unit}</div>
              {days.map((d, i) => (
                <div key={d} className="thd">
                  {d}
                  {s.pairTable && i === days.length - 1 && <span className="pair-heading-unit">{s.unit}</span>}
                </div>
              ))}
            </div>
            {s.rows.map((r) => (
              <div key={r.park} className="tb tr">
                <div className="park" title={r.park}>{r.parkLabel}</div>
                {r.cells.map((c, i) => (
                  <div
                    key={i}
                    className={`tc ${c.today ? "today" : ""} ${c.state} ${c.empty ? "empty" : ""} ${c.today && c.text.length > 9 ? "long" : ""}`}
                    style={s.pairTable ? { "--cell-chars": Math.max(1, c.text.length) } : undefined}
                    title={c.fullText}
                    aria-label={c.fullText || undefined}
                  >
                    {c.text}
                  </div>
                ))}
              </div>
            ))}
          </div>
        ) : null
      ) : (
        <div className={`app-body ${s.checks.length > 5 ? "many" : ""}`}>
          {nStats ? (
            <div className="tiles" style={{ gridTemplateColumns: `repeat(${nStats}, minmax(0, 1fr))` }}>
              {s.stats.map((t) => (
                <div key={t.label} className="tile">
                  <span className={`tv ${t.tone} ${nStats > 2 ? (t.value.length > 6 ? "long" : "") : "big"}`}>{t.value}</span>
                  <span className="tl" title={t.label}>{t.displayLabel}</span>
                </div>
              ))}
            </div>
          ) : null}
          {s.checks.length ? (
            <div className="checks">
              <div className="checks-h">Проверки модулей</div>
              {/* больше 6 проверок (линии по локациям): две колонки, «online» уже сказано в шапке */}
              <div className={`ck-list ${s.checks.length > 6 ? "two" : ""}`} style={s.checks.length > 6 ? { gridTemplateRows: `repeat(${Math.ceil(s.checks.length / 2)}, minmax(0, 1fr))` } : undefined}>
                {s.checks.map((c) => (
                  <div key={c.label} className="ck">
                    <span className={`dot ${c.state}`} style={{ width: 16, height: 16 }} />
                    <span className="ckl" title={c.label}>{c.displayLabel}</span>
                    <span className={`ckv ${c.state}`}>{s.checks.length > 6 ? c.value.replace(/\s+online$/i, "") : c.value}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      )}
      <Issues issues={s.issues} size={s.kind === "park" ? 30 : 34} />
    </article>
  );
}

function EmergencyCard({ card, wide }) {
  return (
    <div className={`pn ec ${card.status === "down" ? "down" : ""}`}>
      <div className="ec-state">
        <span className={`dot ${card.status}`} style={{ width: 18, height: 18 }} />
        <span className={`ec-word ${card.status}`}>{card.state}</span>
        <span className="grow" />
        {card.isNew ? <span className="new">новое</span> : null}
      </div>
      <div className="ec-name" style={{ minHeight: wide ? 40 : 80 }}>{card.name}</div>
      <div className="ec-lines">
        {card.lines.map((l, k) => (
          <div key={k}>{l.park ? <b>{l.park}: </b> : null}{l.text}</div>
        ))}
      </div>
      {card.because ? <div className="because ec-because">{card.because}</div> : null}
    </div>
  );
}

/*
 * Вход с пульта ТВ: встроенный браузер телевизора не всегда открывает свою клавиатуру,
 * поэтому клавиши на экране. Стрелки двигают выделение, ОК нажимает клавишу.
 * С обычной клавиатуры тоже можно печатать.
 */
// раскладка как на телефоне: сетка из 20 колонок, буква занимает 2, ряд «a…l» сдвинут на половину клавиши
const LETTERS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"];
const SYMBOLS = ["!#$%&*()+=", "/?:;,'\"~^", "[]{}|\\`"];
const PAD = { id: "pad", span: 1 };

function keyRows(mode) {
  const [r1, r2, r3] = mode === "sym" ? SYMBOLS : LETTERS;
  const keys = (row) => [...row].map((c) => ({ id: "c:" + (mode === "up" ? c.toUpperCase() : c), span: 2 }));
  return [
    [{ id: "f:username", span: 10 }, { id: "f:password", span: 10 }],
    keys("1234567890"),
    keys(r1),
    [PAD, ...keys(r2), { ...PAD, id: "pad2" }],
    [{ id: "k:shift", span: 3 }, ...keys(r3), { id: "k:del", span: 3 }],
    [{ id: "k:sym", span: 4 }, ...keys("@.-_"), { id: "k:go", span: 8 }],
  ];
}

function LoginScreen({ theme, checking, sessionFailed, onLoggedIn }) {
  const [values, setValues] = useState({ username: "", password: "" });
  const [field, setField] = useState("username");
  const [mode, setMode] = useState("low");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const gridRef = useRef(null);
  const rows = keyRows(mode);
  const ready = values.username && values.password && !busy;

  // начальная клавиша: поле «Логин»
  useEffect(() => {
    if (!checking) gridRef.current?.querySelector("button")?.focus();
  }, [checking]);

  const type = (fn) => {
    setError("");
    setValues((v) => ({ ...v, [field]: fn(v[field]) }));
  };

  async function submit() {
    if (!ready) return;
    setBusy(true);
    setError("");
    try {
      await login(values.username, values.password);
      onLoggedIn();
    } catch (loginError) {
      setError(loginError.message);
    } finally {
      setBusy(false);
    }
  }

  function press(id) {
    const [kind, rest] = [id.slice(0, 2), id.slice(2)];
    if (kind === "f:") return setField(rest);
    if (kind === "c:") return type((v) => v + rest);
    if (id === "k:shift") return setMode((m) => (m === "up" ? "low" : "up"));
    if (id === "k:sym") return setMode((m) => (m === "sym" ? "low" : "sym"));
    if (id === "k:del") return type((v) => v.slice(0, -1));
    if (id === "k:go") {
      if (field === "username" && !values.password) return setField("password");
      return submit();
    }
  }

  // стрелки двигают выделение по сетке, обычная клавиатура печатает
  function onKeyDown(event) {
    const el = document.activeElement;
    const dir = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[event.key];
    if (dir) {
      event.preventDefault();
      const r = Number(el?.dataset.row ?? 0);
      const c = Number(el?.dataset.col ?? 0);
      let target;
      if (dir[0]) {
        const row = rows[r + dir[0]];
        target = row && findCol(row, c);
        if (target) target = [r + dir[0], target];
      } else {
        const row = rows[r];
        const i = row.indexOf(findCol(row, c)) + dir[1];
        if (row[i] && !row[i].id.startsWith("pad")) target = [r, row[i]];
      }
      if (target) [...gridRef.current.querySelectorAll("button")].find((b) => b.dataset.id === target[1].id)?.focus();
      return;
    }
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === "Backspace") {
      event.preventDefault();
      type((v) => v.slice(0, -1));
    } else if (event.key === "Tab") {
      event.preventDefault();
      setField((f) => (f === "username" ? "password" : "username"));
    } else if (event.key.length === 1 && event.key !== " ") {
      event.preventDefault();
      type((v) => v + event.key);
    } else if (event.key === "Enter" && el?.tagName !== "BUTTON") {
      submit();
    }
  }

  const label = (id) =>
    ({
      "k:shift": "⇧",
      "k:sym": mode === "sym" ? "abc" : "?123",
      "k:del": "⌫",
      "k:go": busy ? "Входим" : field === "username" && !values.password ? "Далее" : "Войти",
    })[id] ?? id.slice(2);

  return (
    <div className={`login-screen th-${theme}`}>
      <div className={`login-card ${checking ? "" : "wide"}`}>
        <h1>IT Monitoring</h1>
        {checking ? (
          <p className="login-note">{sessionFailed ? "Нет связи с сервером. Повторяем подключение" : "Проверяем вход"}</p>
        ) : (
          <>
          <form className="login-native" onSubmit={(event) => { event.preventDefault(); submit(); }}>
            <label htmlFor="tv-username">Логин</label>
            <input id="tv-username" name="username" autoComplete="username" value={values.username}
              onChange={(event) => setValues({ ...values, username: event.target.value })} required />
            <label htmlFor="tv-password">Пароль</label>
            <input id="tv-password" name="password" type="password" autoComplete="current-password" value={values.password}
              onChange={(event) => setValues({ ...values, password: event.target.value })} required />
            <button type="submit" disabled={!ready}>{busy ? "Входим" : "Войти"}</button>
          </form>
          <div className="kb" ref={gridRef} onKeyDown={onKeyDown}>
            {rows.map((row, r) => {
              let col = 0;
              return row.map((k) => {
                const start = col;
                col += k.span;
                if (k.id.startsWith("pad")) return <span key={k.id} style={{ gridColumn: `span ${k.span}` }} />;
                const isField = k.id.startsWith("f:");
                const name = k.id.slice(2);
                return (
                  <button
                    key={k.id}
                    type="button"
                    data-id={k.id}
                    data-row={r}
                    data-col={start + (k.span - 1) / 2}
                    style={{ gridColumn: `span ${k.span}` }}
                    className={isField ? `kb-field ${field === name ? "on" : ""}` : `kb-key ${k.id === "k:go" ? "go" : ""} ${(k.id === "k:shift" && mode === "up") || (k.id === "k:sym" && mode === "sym") ? "on" : ""}`}
                    onClick={() => press(k.id)}
                  >
                    {isField ? (
                      <>
                        <span className="kb-label">{name === "username" ? "Логин" : "Пароль"}</span>
                        <span className="kb-value">{name === "password" ? "•".repeat(values.password.length) : values.username}</span>
                      </>
                    ) : (
                      label(k.id)
                    )}
                  </button>
                );
              });
            })}
          </div>
          {error ? <div className="login-error" role="alert">{error}</div> : null}
          </>
        )}
      </div>
    </div>
  );
}

// клавиша ряда, которая накрывает колонку col (пустой отступ отдаёт соседнюю клавишу)
function findCol(row, col) {
  let start = 0;
  for (let i = 0; i < row.length; i++) {
    const k = row[i];
    if (col < start + k.span) return k.id.startsWith("pad") ? row[i === 0 ? 1 : i - 1] : k;
    start += k.span;
  }
  return row[row.length - 1].id.startsWith("pad") ? row[row.length - 2] : row[row.length - 1];
}
