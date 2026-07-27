import { useEffect, useMemo, useState } from "react";
import { fetchDashboard } from "./api";

const LABEL = {
  working: "Работает",
  warning: "Внимание",
  down: "Сбой",
  no_data: "Нет данных",
};

const STATUS_ORDER = { down: 0, warning: 1, no_data: 2, working: 3 };
const APP_SLOTS = 4;
const APP_PROBLEM_SLOTS = 2;
const APP_HEALTHY_SLOTS = 2;
const PARK_SLOTS = 4;
const PARK_PROBLEM_SLOTS = 2;
const PARK_HEALTHY_SLOTS = 2;

const MONTHS = [
  "января",
  "февраля",
  "марта",
  "апреля",
  "мая",
  "июня",
  "июля",
  "августа",
  "сентября",
  "октября",
  "ноября",
  "декабря",
];

const WEEKDAYS = [
  "воскресенье",
  "понедельник",
  "вторник",
  "среда",
  "четверг",
  "пятница",
  "суббота",
];

const pad2 = (value) => String(value).padStart(2, "0");
const fmt = (value) => Math.round(value).toLocaleString("ru-RU");
const isPairCell = (value) => Array.isArray(value);

function totalCells(values) {
  if (values.some(isPairCell)) {
    return values.reduce(
      (sum, value) => {
        const pair = isPairCell(value) ? value : [value, value];
        return { in: sum.in + pair[0], out: sum.out + pair[1] };
      },
      { in: 0, out: 0 },
    );
  }

  return values.reduce((sum, value) => sum + value, 0);
}

function serviceToday(service) {
  if (service.type === "park-table") {
    return totalCells(service.rows.map((row) => row.values[row.values.length - 1]));
  }

  return service.today;
}

function serviceWeek(service) {
  if (service.type === "park-table") {
    return totalCells(service.rows.flatMap((row) => row.values));
  }

  return service.week;
}

function fmtMetric(value) {
  return typeof value === "object" ? `${fmt(value.in)}/${fmt(value.out)}` : fmt(value);
}

function fmtCell(value) {
  return isPairCell(value) ? `${fmt(value[0])}/${fmt(value[1])}` : fmt(value);
}

function serviceErrors(service) {
  return service.errors || 0;
}

function errClass(errors) {
  if (errors === 0) return "";
  return errors >= 5 ? "bad" : "mid";
}

function rowState(row, index) {
  return row.states?.[index] || row.states?.[String(index)] || "ok";
}

function latestState(row) {
  return rowState(row, row.values.length - 1);
}

function rotate(items, page, size) {
  if (items.length <= size) return items.slice();
  const start = (page * size) % items.length;
  return Array.from({ length: size }, (_, index) => items[(start + index) % items.length]);
}

function smartParkRows(service, page) {
  const problemRows = service.rows.filter((row) => latestState(row) !== "ok");
  const healthyRows = service.rows.filter((row) => latestState(row) === "ok");

  let problemSlots = problemRows.length ? Math.min(PARK_PROBLEM_SLOTS, problemRows.length) : 0;
  let healthySlots = healthyRows.length ? Math.min(PARK_HEALTHY_SLOTS, healthyRows.length) : 0;
  let remaining = PARK_SLOTS - problemSlots - healthySlots;

  while (remaining > 0) {
    const problemRoom = Math.max(0, problemRows.length - problemSlots);
    const healthyRoom = Math.max(0, healthyRows.length - healthySlots);
    if (!problemRoom && !healthyRoom) break;
    if (healthyRoom >= problemRoom && healthyRoom > 0) {
      healthySlots += 1;
    } else {
      problemSlots += 1;
    }
    remaining -= 1;
  }

  return {
    shown: rotate(problemRows, page, problemSlots).concat(rotate(healthyRows, page, healthySlots)),
    problemSet: new Set(problemRows),
    healthyCount: healthyRows.length,
    problemSlots,
    healthySlots,
  };
}

function visibleApps(apps, page) {
  const pinned = apps
    .filter((service) => service.status !== "working")
    .sort((left, right) => STATUS_ORDER[left.status] - STATUS_ORDER[right.status] || left.name.localeCompare(right.name, "ru"));
  const healthy = apps.filter((service) => service.status === "working");

  let problemSlots = pinned.length ? Math.min(APP_PROBLEM_SLOTS, pinned.length) : 0;
  let healthySlots = healthy.length ? Math.min(APP_HEALTHY_SLOTS, healthy.length) : 0;
  let remaining = APP_SLOTS - problemSlots - healthySlots;

  while (remaining > 0) {
    const problemRoom = Math.max(0, pinned.length - problemSlots);
    const healthyRoom = Math.max(0, healthy.length - healthySlots);
    if (!problemRoom && !healthyRoom) break;
    if (healthyRoom >= problemRoom && healthyRoom > 0) {
      healthySlots += 1;
    } else {
      problemSlots += 1;
    }
    remaining -= 1;
  }

  return {
    shown: rotate(pinned, page, problemSlots).concat(rotate(healthy, page, healthySlots)),
    pinnedCount: pinned.length,
    healthyCount: healthy.length,
    problemSlots,
    healthySlots,
  };
}

function visibleParkServices(tables, page) {
  const rotatingIds = new Set(["restaurant_qr", "nps"]);
  const fixed = tables.filter((service) => !rotatingIds.has(service.service_id));
  const rotating = ["restaurant_qr", "nps"]
    .map((serviceId) => tables.find((service) => service.service_id === serviceId))
    .filter(Boolean);
  const selected = rotating.length ? rotating[page % rotating.length] : null;
  return selected ? fixed.concat(selected) : fixed;
}

function shortName(name) {
  return name
    .replace("Мобильное приложение HR", "HR Tech")
    .replace("HR МП", "HR Tech")
    .replace("Мобильное приложение Касса", "Прил. Касса")
    .replace("Мобильное приложение", "Avatariya МП")
    .replace("Рестораны QR", "QR")
    .replace("Контроль СКУД", "СКУД")
    .replace("NPS рассылки", "NPS")
    .replace("КСО Парк", "КСО")
    .replace("Отзывы 2ГИС", "2ГИС")
    .replace("Линии провайдера", "Линии")
    .replace("SIP-телефония", "SIP");
}

function useClock() {
  const [time, setTime] = useState(new Date());

  useEffect(() => {
    const timer = window.setInterval(() => setTime(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  return time;
}

function App() {
  const [dashboard, setDashboard] = useState(null);
  const [error, setError] = useState("");
  const [parkRowsPage, setParkRowsPage] = useState(0);
  const [parkServicePage, setParkServicePage] = useState(0);
  const [appPage, setAppPage] = useState(0);
  const clock = useClock();

  async function loadDashboard() {
    try {
      const payload = await fetchDashboard();
      setDashboard(payload);
      setError("");
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  useEffect(() => {
    loadDashboard();
    const timer = window.setInterval(loadDashboard, 45000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setParkRowsPage((page) => page + 1), 15000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setParkServicePage((page) => page + 1), 30000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setAppPage((page) => page + 1), 18000);
    return () => window.clearInterval(timer);
  }, []);

  const services = dashboard?.services || [];
  const events = dashboard?.events || [];
  const dateLabels = dashboard?.date_labels?.map((date) => date.slice(5).split("-").reverse().join(".")) || [];
  const tables = services.filter((service) => service.type === "park-table");
  const apps = services.filter((service) => service.type === "app");
  const visibleTables = visibleParkServices(tables, parkServicePage);
  const counts = useMemo(() => buildCounts(services), [services]);
  const appSelection = visibleApps(apps, appPage);
  const updatedAt = dashboard?.generated_at ? new Date(dashboard.generated_at) : clock;

  return (
    <div className="stage">
      <Header clock={clock} updatedAt={updatedAt} counts={counts} total={services.length} />
      <ServiceStrip services={services} />

      <main className="main">
        <div className="rowwrap">
          <div className="caption">
            <div className="ct">Парки · бизнес-метрики</div>
            <div className="cn"><span className="pin">2 проблемных + 2 остальных</span> · парки 15с · QR / NPS 30с</div>
          </div>
          <section className="park-row">
            {visibleTables.map((service, index) => (
              <ParkTableCard
                key={service.service_id}
                service={service}
                dateLabels={dateLabels}
                parkPage={parkRowsPage}
                delay={index * 60}
              />
            ))}
          </section>
        </div>

        <div className="rowwrap">
          <div className="caption">
            <div className="ct">Сервисы и интеграции</div>
            <div className="cn">
              <span className="pin">{appSelection.problemSlots} проблемных в кадре</span>
              {" · "}
              {appSelection.healthySlots} здоровых в кадре
              {" · "}
              смена каждые 18с
            </div>
          </div>
          <section className="app-row" style={{ "--app-columns": Math.max(appSelection.shown.length, 1) }}>
            {appSelection.shown.map((service, index) => (
              <AppCard
                key={service.service_id}
                service={service}
                delay={(visibleTables.length + index) * 60}
              />
            ))}
          </section>
        </div>
      </main>

      <Ticker events={events} error={error} />
    </div>
  );
}

function Header({ clock, updatedAt, counts, total }) {
  const dateText = `${capitalize(WEEKDAYS[clock.getDay()])}, ${clock.getDate()} ${MONTHS[clock.getMonth()]} ${clock.getFullYear()}`;
  const updatedText = `${pad2(updatedAt.getHours())}:${pad2(updatedAt.getMinutes())}`;

  return (
    <header className="head">
      <div className="brand">
        <div className="logo">IT</div>
        <div>
          <h1>IT Monitoring</h1>
          <div className="sub">AVATARIYA · Operations</div>
        </div>
      </div>
      <Verdict counts={counts} total={total} />
      <div className="clockwrap">
        <div className="clock tnum">
          {pad2(clock.getHours())}:{pad2(clock.getMinutes())}
          <span className="sec">:{pad2(clock.getSeconds())}</span>
        </div>
        <div className="datestr">{dateText}</div>
        <div className="refreshed">
          <span className="freshdot" />
          обновлено <span className="tnum">{updatedText}</span>
        </div>
      </div>
    </header>
  );
}

function Verdict({ counts, total }) {
  const safeTotal = Math.max(total, 1);
  const okPercent = Math.round((counts.working / safeTotal) * 100);
  const attention = counts.warning + counts.down;
  const tone = counts.down > 0 ? "down" : counts.warning > 0 ? "warning" : "working";
  const verdict = counts.down > 0
    ? `${attention} ${plural(attention, ["сервис требует", "сервиса требуют", "сервисов требуют"])} внимания · ${counts.down} крит.`
    : counts.warning > 0
      ? `${counts.warning} ${plural(counts.warning, ["сервис требует", "сервиса требуют", "сервисов требуют"])} внимания`
      : "Все системы в норме";

  return (
    <div className="verdict">
      <div className="ringMeter" style={{ "--pct": `${okPercent * 3.6}deg`, "--ring-color": `var(--${tone === "working" ? "ok" : tone === "warning" ? "warn" : "down"})` }}>
        <div className="pct"><b>{okPercent}%</b><small>в норме</small></div>
      </div>
      <div className="vtext">
        <div className={`big ${tone}`}>{verdict}</div>
        <div className="row">
          <div className="vc ok"><span className="d" /><span>{counts.working}</span><span className="l">работают</span></div>
          <div className="vc warn"><span className="d" /><span>{counts.warning}</span><span className="l">внимание</span></div>
          <div className="vc down"><span className="d" /><span>{counts.down}</span><span className="l">сбой</span></div>
        </div>
      </div>
    </div>
  );
}

function ServiceStrip({ services }) {
  const sorted = [...services].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]);

  return (
    <div className="strip">
      <div className="lead">Все сервисы <b>{services.length}</b>:</div>
      <div className="segs">
        {sorted.map((service) => (
          <span key={service.service_id} className={`chip ${service.status}`} title={`${service.name} - ${LABEL[service.status]}`}>
            <span className="cd" />
            {shortName(service.name)}
          </span>
        ))}
      </div>
    </div>
  );
}

function ParkTableCard({ service, dateLabels, parkPage, delay }) {
  const today = serviceToday(service);
  const week = serviceWeek(service);
  const errors = serviceErrors(service);
  const { shown, problemSet } = smartParkRows(service, parkPage);
  const reason = service.status !== "working"
    ? service.issues?.find((issue) => issue.tone !== "ok")?.text || "повышенное число ошибок"
    : "";

  return (
    <article className={`card detail ${service.status}`} style={{ animationDelay: `${delay}ms` }}>
      <div className="card-head">
        <div className="head-left">
          <span className="svc-name" title={service.name}>{service.name}</span>
          <span className={`tag ${service.status === "working" ? "core" : "attn"}`}>{service.status === "working" ? "парки" : "требует внимания"}</span>
        </div>
        <div className="badge"><span className="bd" />{LABEL[service.status]}</div>
      </div>
      <div className="summary">
        <div className="metric">
          <span className={`big tnum ${typeof today === "object" ? "pair" : ""}`}>{fmtMetric(today)}</span>
          <span className="unit">{service.unit} сегодня</span>
        </div>
        <div className="meta-line">
          <span>7 дней: <b className="tnum">{fmtMetric(week)}</b></span>
          <span>Парки: <b>{service.rows.length}</b></span>
          <span className={errClass(errors)}>Ошибки: <b>{errors}</b></span>
        </div>
      </div>
      <div className="detail-body">
        {reason ? <Reason status={service.status} text={reason} /> : null}
        <div className="park-table-wrap">
          <table className={`park-table ${typeof today === "object" ? "pair-table" : ""}`}>
            <thead>
              <tr>
                <th>Парк</th>
                {dateLabels.map((label) => <th key={label}>{label}</th>)}
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => {
                const latest = latestState(row);
                const pinned = problemSet.has(row);
                return (
                  <tr key={row.park}>
                    <td>
                      <span className={`park-cell ${pinned ? "pinned" : ""}`}>
                        <span className={`dot ${latest}`} />
                        <span>{row.park}</span>
                      </span>
                    </td>
                    {row.values.map((value, index) => (
                      <td key={index} className={`cell ${rowState(row, index)} tnum`}>{fmtCell(value)}</td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      <div className="park-issues">
        {(service.issues || []).map((issue, index) => (
          <span key={index} className={`issue ${issue.tone}`}>{issue.text}</span>
        ))}
      </div>
    </article>
  );
}

function AppCard({ service, delay }) {
  if (service.service_id === "internet_lines" && service.locations?.length) {
    return <InternetLinesCard service={service} delay={delay} />;
  }

  const errors = serviceErrors(service);
  const badCheck = service.checks?.find((check) => check.state !== "ok");
  const reason = service.status !== "working" && badCheck
    ? `${badCheck.label}: ${badCheck.value}`
    : "";

  return (
    <article className={`card app ${service.status}`} style={{ animationDelay: `${delay}ms` }}>
      <div className="card-head">
        <div className="head-left">
          <span className="svc-name" title={service.name}>{service.name}</span>
          <span className={`tag ${service.status === "working" ? "review" : "attn"}`}>{service.status === "working" ? "обзор" : "требует внимания"}</span>
        </div>
        <div className="badge"><span className="bd" />{LABEL[service.status]}</div>
      </div>
      <div className="summary">
        <div className="metric"><span className="big tnum">{fmt(service.today)}</span><span className="unit">{service.unit}</span></div>
        <div className="meta-line"><span>{service.metaLabel || "7 дней"}: <b className="tnum">{fmt(service.week)}</b></span></div>
      </div>
      <div className="app-body">
        {reason ? <Reason status={service.status} text={reason} /> : null}
        <div className="app-metrics">
          {(service.stats || []).map((stat) => (
            <div key={stat.label} className={`stat ${stat.tone || ""}`}>
              <div className="v tnum">{stat.value}</div>
              <div className="l">{stat.label}</div>
            </div>
          ))}
        </div>
        <div className="check-list">
          {(service.checks || []).map((check) => (
            <div key={check.label} className="check">
              <span className="label">{check.label}</span>
              <span className={`state ${check.state}`}><span className="d" />{check.value}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="foot">
        <span className={errClass(errors)}>Ошибки: <b>{errors}</b></span>
        <span className="fresh-small">обновлено <span className="tnum">{service.updated}</span></span>
      </div>
    </article>
  );
}

function InternetLinesCard({ service, delay }) {
  const summary = service.summary || {};
  const onlinePercent = Number(summary.online_percent || 0);
  const availability = summary.availability_24h;

  return (
    <article className={`card app internet-card ${service.status}`} style={{ animationDelay: `${delay}ms` }}>
      <div className="card-head">
        <div className="head-left">
          <span className="svc-name" title={service.name}>{service.name}</span>
          <span className={`tag ${service.status === "working" ? "review" : "attn"}`}>
            {summary.total_locations || service.locations.length} локации
          </span>
        </div>
        <div className="badge"><span className="bd" />{LABEL[service.status]}</div>
      </div>

      <div className="internet-overview">
        <div className="internet-percent">
          <span className="value tnum">{formatCurrentPercent(onlinePercent)}</span>
          <span className="label">линий доступно сейчас</span>
        </div>
        <div className="internet-kpis">
          <div><b className="tnum">{summary.online_lines}/{summary.total_lines}</b><span>online</span></div>
          <div><b className="tnum">{formatAvailability(availability)}</b><span>за 24 часа</span></div>
        </div>
      </div>

      <div className="internet-locations">
        {service.locations.map((location) => (
          <div key={location.code} className={`internet-location ${location.status}`}>
            <div className="internet-location-head">
              <span className="location-title"><span className="location-dot" />{location.name}</span>
              <span className="location-count tnum">{location.online_lines}/{location.total_lines}</span>
            </div>
            <div className="internet-lines-list">
              {location.lines.map((line) => (
                <div key={line.code} className={`internet-line ${line.status}`} title={`${line.provider} · ${line.host}`}>
                  <div className="line-main">
                    <span className="line-provider">{line.provider}</span>
                    <span className="line-availability tnum">{formatAvailability(line.availability_24h)}</span>
                  </div>
                  <div className="line-meta">
                    <span className="line-host tnum">{line.host}</span>
                    <span className="line-latency tnum">{formatLatency(line.latency_ms)}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      <div className="foot">
        <span>Локации: <b>{summary.online_locations}/{summary.total_locations}</b></span>
        <span className="fresh-small">обновлено <span className="tnum">{service.updated}</span></span>
      </div>
    </article>
  );
}

function formatCurrentPercent(value) {
  return `${Number(value).toFixed(value % 1 ? 1 : 0)}%`;
}

function formatAvailability(value) {
  return value === null || value === undefined ? "—" : `${Number(value).toFixed(2)}%`;
}

function formatLatency(value) {
  return value === null || value === undefined ? "нет ping" : `${Number(value).toFixed(1)} мс`;
}

function Reason({ status, text }) {
  return (
    <div className={`reason ${status === "down" ? "down" : ""}`}>
      <span className="ic">{status === "down" ? "●" : "▲"}</span>
      <span>{text}</span>
    </div>
  );
}

function Ticker({ events, error }) {
  const visibleEvents = error
    ? [{ lvl: "down", svc: "Backend", txt: error }]
    : events;
  const eventMarkup = [...visibleEvents, ...visibleEvents];

  return (
    <footer className="ticker">
      <span className="ttag"><span className="sq" />События</span>
      <div className="track-wrap">
        <div className="track">
          {eventMarkup.map((event, index) => (
            <span key={`${event.svc}-${index}`} className={`ev ${event.lvl}`}>
              <span className="lvl" />
              <b>{event.svc}</b>
              <span className="svc"> - {event.txt}</span>
            </span>
          ))}
        </div>
      </div>
    </footer>
  );
}

function buildCounts(services) {
  return services.reduce(
    (counts, service) => ({ ...counts, [service.status]: (counts[service.status] || 0) + 1 }),
    { working: 0, warning: 0, down: 0, no_data: 0 },
  );
}

function plural(value, forms) {
  const absolute = Math.abs(value) % 100;
  const last = absolute % 10;
  if (absolute > 10 && absolute < 20) return forms[2];
  if (last > 1 && last < 5) return forms[1];
  if (last === 1) return forms[0];
  return forms[2];
}

function capitalize(value) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

export default App;
