// Модель ТВ-экрана: из ответа /monitoring/dashboard/ получается то, что видно на экране.
// Здесь нет React, поэтому всё проверяется тестами в model.test.js.

const STATUS = { working: "ok", warning: "warning", down: "down", no_data: "no_data" };
const RANK = { down: 0, warning: 1, no_data: 1, ok: 2 };
const TONE = { down: "down", warn: "warn", warning: "warn" };

// Эти сервисы используют Big Data в собственном опросе.
const DEPENDS = { mobile_kassa: "bigdata", nps: "bigdata" };

// Короткие подписи для нижней строки и названия, которые не влезают в карточку.
const SHORT = {
  access_control: "СКУД", kso_park: "КСО", restaurant_qr: "QR", nps: "NPS", internet_lines: "Интернет",
  mobile_kassa: "Касса", gis_reviews: "2ГИС", avapass: "AvaPass", mobile_app: "МП", smsc: "SMSC",
  bigdata: "Big Data", webkassa: "Web Kassa", hr_mobile_app: "HR Tech",
};
const NAME = { mobile_kassa: "Мобильная касса" };

export const EMERGENCY_MIN = 3;
export const NEW_FOR_MS = 15 * 60 * 1000;
export const PAGE_MS = 20000;
export const HOT_PAGE_MS = 30000;
const MAX_ISSUES = 3;

export function plural(n, one, few, many) {
  const m = n % 10, h = n % 100;
  if (m === 1 && h !== 11) return one;
  if (m >= 2 && m <= 4 && (h < 12 || h > 14)) return few;
  return many;
}

export const fmt = (v) => (v == null || Number.isNaN(v) ? "—" : Math.round(v).toLocaleString("ru-RU"));
const isPair = Array.isArray;
// В паре без пробела в тысячах: «7191/1520» помещается в узкий столбец.
const pairText = (p) => p.every((v) => v == null) ? "—" : p.map((v) => v == null ? "—" : Math.round(v)).join("/");
const pad2 = (n) => String(n).padStart(2, "0");
export const hhmm = (d) => `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;

const PARK_TYPES = {
  "rock world": "RW",
  "ice world": "IW",
  "winter world": "IW",
  "water world": "WW",
  "magic forest": "MF",
};
const PARK_CITIES = ["Almaty", "Astana", "Karaganda", "Taraz", "Shymkent", "Tashkent"];
const parkTypePattern = Object.keys(PARK_TYPES).join("|");
const parkCityPattern = PARK_CITIES.join("|");
const parkNamePattern = new RegExp(
  `\\b(?:(${parkCityPattern})\\s+(${parkTypePattern})|(${parkTypePattern})\\s+(${parkCityPattern})|(${parkTypePattern}))\\b`,
  "gi",
);

export function shortParkNames(text) {
  return String(text ?? "").replace(parkNamePattern, (_, cityFirst, typeAfter, typeFirst, cityAfter, typeOnly) => {
    const type = PARK_TYPES[(typeAfter || typeFirst || typeOnly).toLowerCase()];
    const city = cityFirst || cityAfter;
    return city ? `${type} ${PARK_CITIES.find((name) => name.toLowerCase() === city.toLowerCase())}` : type;
  });
}

// «Water World: 1 турникет offline» → парк жирным и текст отдельно.
export function splitIssue(text) {
  const m = /^([^:]{2,40}):\s+(.+)$/s.exec(text || "");
  return m ? { park: m[1], text: m[2] } : { park: "", text: text || "" };
}

function cellState(row, i) {
  const s = row.states?.[i] ?? row.states?.[String(i)];
  return TONE[s] || "";
}

function today(service) {
  if (service.type === "park-table" && service.rows?.length) {
    const last = service.rows.map((r) => r.values[r.values.length - 1]).filter(
      (v) => isPair(v) ? v.some((n) => n != null) : v != null,
    );
    if (!last.length) return null;
    if (last.some(isPair)) return last.reduce((a, v) => [a[0] + (v?.[0] ?? 0), a[1] + (v?.[1] ?? 0)], [0, 0]);
    return last.reduce((a, v) => a + v, 0);
  }
  return service.today ?? null;
}

export function normalize(s) {
  const status = STATUS[s.status] || "no_data";
  const t = today(s);
  const n = isPair(t) ? `${fmt(t[0])}/${fmt(t[1])}` : fmt(t);
  const rows = s.rows || [];
  const pairTable = rows.some((r) => r.values.some(isPair));
  const issues = (s.issues || []).filter((i) => i.text).map((i) => ({ ...splitIssue(shortParkNames(i.text)), tone: TONE[i.tone] || "" }));
  const checks = (s.checks || []).map((c) => ({
    label: c.label,
    displayLabel: shortParkNames(c.label),
    value: shortParkNames(String(c.value ?? "—")),
    state: STATUS[c.state] || (c.state === "warn" ? "warning" : c.state === "ok" ? "ok" : "no_data"),
  }));
  // У приложения без текста проблемы берём первую плохую проверку.
  if (status !== "ok" && !issues.some((i) => i.tone) && s.type !== "park-table") {
    const bad = checks.find((c) => c.state !== "ok");
    if (bad) issues.unshift({ park: "", text: `${bad.displayLabel}: ${bad.value}`, tone: bad.state === "down" ? "down" : "warn" });
  }
  return {
    id: s.service_id,
    name: NAME[s.service_id] || s.name,
    short: SHORT[s.service_id] || s.name,
    kind: s.type === "park-table" ? "park" : "app",
    status, n, unit: s.unit || "",
    secondary: s.secondaryValue != null || s.week != null
      ? { label: s.metaLabel || "7 дней", value: fmt(s.secondaryValue ?? s.week) }
      : null,
    pairTable,
    rows: rows.map((r) => ({
      park: r.park,
      parkLabel: shortParkNames(r.park),
      cells: r.values.map((v, i) => {
        const isToday = i === r.values.length - 1;
        // В прошлых днях пары показываем только первым числом (вход или «пришло»): дробь не влезает в узкий столбец.
        const first = isPair(v) && !isToday ? v[0] : v;
        const text = isPair(first) ? pairText(first) : pairTable && first != null ? String(Math.round(first)) : fmt(first);
        return { text, fullText: isPair(v) ? pairText(v) : undefined, state: cellState(r, i), today: isToday, empty: text === "—" };
      }),
    })),
    issues,
    stats: (s.stats || []).map((x) => ({ label: x.label, displayLabel: shortParkNames(x.label), value: shortParkNames(String(x.value)), tone: TONE[x.tone] || "" })),
    checks,
  };
}

// Как давно у сервиса сменилось состояние к худшему: для метки «новое» и звука.
// prev хранится в localStorage между перезагрузками.
export function trackChanges(prev, services, now) {
  const next = {};
  let newlyDown = false;
  for (const s of services) {
    const p = prev[s.id];
    if (!p) { next[s.id] = { status: s.status, since: 0 }; continue; }
    if (RANK[s.status] < RANK[p.status]) {
      next[s.id] = { status: s.status, since: now };
      if (s.status === "down") newlyDown = true;
    } else if (RANK[s.status] > RANK[p.status]) next[s.id] = { status: s.status, since: 0 };
    else next[s.id] = p;
  }
  return { map: next, newlyDown };
}

const cap = (list, n, more) => (list.length > n ? [...list.slice(0, n - 1), more(list.length - n + 1)] : list);

// Одна и та же беда в нескольких парках одной строкой.
function group(list) {
  return list.reduce((acc, i) => {
    const g = i.park && acc.find((x) => x.park && x.text === i.text);
    if (g) g.park += ", " + i.park; else acc.push({ ...i });
    return acc;
  }, []);
}

export function buildScreen(raw, { changes = {}, now = Date.now(), offline = false, lastOk = null } = {}) {
  const base = raw.map(normalize);
  const byId = Object.fromEntries(base.map((s) => [s.id, s]));
  const all = base.map((s) => {
    const dep = DEPENDS[s.id] && byId[DEPENDS[s.id]]?.status === "down" && s.status !== "ok" ? DEPENDS[s.id] : "";
    const since = changes[s.id]?.since || 0;
    const issues = s.issues.length > MAX_ISSUES ? cap(s.issues, MAX_ISSUES, (k) => ({ park: "", text: "и ещё " + k, tone: s.issues[MAX_ISSUES - 1].tone })) : s.issues;
    return { ...s, issues, allIssues: s.issues, dep, because: dep ? "Связанный сбой: " + byId[dep].name : "", isNew: s.status !== "ok" && since > 0 && now - since < NEW_FOR_MS };
  });
  const order = new Map(all.map((s, i) => [s.id, i]));
  const key = (s) => RANK[s.status] * 2 + (s.dep ? 1 : 0);
  const seq = [...all].sort((a, b) => key(a) - key(b) || order.get(a.id) - order.get(b.id));
  const down = seq.filter((s) => s.status === "down");
  const probs = seq.filter((s) => s.status !== "ok");
  const ok = seq.filter((s) => s.status === "ok");
  const deps = down.length ? all.filter((s) => s.dep === down[0].id) : [];

  let top = { tone: "ok", title: "Всё работает", sub: `Все ${all.length} ${plural(all.length, "сервис", "сервиса", "сервисов")} в норме` };
  if (offline) top = { tone: "off", title: "Нет связи с сервером", sub: lastOk ? `Показаны данные на ${hhmm(lastOk)}, они могли устареть` : "Данные ещё не получены" };
  else if (!all.length) top = { tone: "off", title: "Нет данных мониторинга", sub: "Список сервисов пока пуст" };
  else if (down.length >= EMERGENCY_MIN) {
    const rest = [probs.length > down.length ? "ещё " + (probs.length - down.length) + " с замечаниями" : "", ok.length ? ok.length + " без замечаний" : ""].filter(Boolean);
    top = { tone: "down", title: down.length === all.length ? `Сбой у всех ${all.length} сервисов` : `Сбой у ${down.length} ${plural(down.length, "сервиса", "сервисов", "сервисов")}`, sub: ["Все проблемы на одном экране", ...rest].join(" · ") };
  } else if (deps.length) top = { tone: "down", title: "Сбой: " + down[0].name, sub: "Связанные сервисы: " + deps.map((s) => s.name).join(", ") };
  else if (down.length === 2) {
    const both = down[0].name.length + down[1].name.length > 30 ? down.map((s) => s.short) : down.map((s) => s.name);
    top = { tone: "down", title: `Сбой: ${both[0]} и ${both[1]}`, sub: [probs.length > 2 ? "ещё " + (probs.length - 2) + " с замечаниями" : "", ok.length + " без замечаний"].filter(Boolean).join(" · ") };
  } else if (down.length === 1) {
    const i = down[0].issues.find((x) => x.tone) || down[0].issues[0];
    top = { tone: "down", title: "Сбой: " + down[0].name, sub: [i ? (i.park ? i.park + ": " : "") + i.text : "", probs.length > 1 ? "ещё " + (probs.length - 1) + " с замечаниями" : ""].filter(Boolean).join(" · ") };
  } else if (probs.length) top = { tone: "warn", title: `Замечания у ${probs.length} ${plural(probs.length, "сервиса", "сервисов", "сервисов")}`, sub: probs.map((x) => x.short).join(", ") + (ok.length ? " · остальные " + ok.length + " без замечаний" : "") };

  const emergency = !offline && down.length >= EMERGENCY_MIN;

  // По 2 на экран, проблемные первыми, на одном экране продукты одного вида.
  const P = seq.filter((s) => s.kind === "park"), A = seq.filter((s) => s.kind === "app");
  const pages = [];
  while (P.length || A.length) {
    const fromP = P.length && (!A.length || key(P[0]) <= key(A[0]));
    pages.push((fromP ? P : A).splice(0, 2));
  }

  const STATE = { down: "Сбой", warning: "Требует внимания", no_data: "Нет данных" };
  const bad = seq.filter((s) => s.status !== "ok");
  const wide = bad.length + (ok.length ? 1 : 0) > 10;
  const cards = bad.map((s) => {
    const lines = group(s.allIssues.filter((i) => i.tone).length ? s.allIssues.filter((i) => i.tone) : s.checks.filter((c) => c.state !== "ok").map((c) => ({ park: "", text: `${c.displayLabel}: ${c.value}` })));
    return { id: s.id, name: s.name, status: s.status, isNew: s.isNew, state: STATE[s.status], because: s.because, lines: cap(lines, wide ? 1 : 2, (k) => ({ park: "", text: "и ещё " + k })) };
  });
  if (ok.length) cards.push({ id: "ok", name: ok.length <= 2 ? ok.map((s) => s.name).join(", ") : ok.length + " " + plural(ok.length, "сервис", "сервиса", "сервисов"), status: "ok", isNew: false, state: "В норме", because: "", lines: ok.length <= 2 ? [] : [{ park: "", text: ok.map((s) => s.name).join(", ") }] });

  return {
    top, emergency, pages, seq, cards, wide,
    cols: wide ? Math.ceil(cards.length / 3) : Math.ceil(cards.length / 2),
    // меняется при новом сбое: тогда листание начинается с первого экрана
    alertKey: down.map((s) => s.id).join(","),
  };
}
