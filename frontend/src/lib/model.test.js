// Запуск: npm test (node --test, без библиотек).
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildScreen, normalize, splitIssue, trackChanges, plural, NEW_FOR_MS } from "./model.js";
import { demoPayload, SCENARIOS } from "../demo.js";

const screen = (name, opts = {}) => {
  const { payload, offline } = demoPayload(name);
  return buildScreen(payload.services, { offline, lastOk: new Date(2026, 11, 18, 14, 29), ...opts });
};

test("каждая ситуация строится, на экране не больше двух продуктов и все продукты есть", () => {
  for (const name of Object.keys(SCENARIOS)) {
    const s = screen(name);
    assert.ok(s.top.title, name);
    assert.ok(s.pages.every((p) => p.length >= 1 && p.length <= 2), name);
    assert.ok(s.pages.every((p) => p.every((x) => x.kind === p[0].kind)), name + ": на экране разные виды");
    assert.equal(s.pages.flat().length, 11, name);
  }
});

test("всё работает", () => {
  const s = screen("allok");
  assert.equal(s.top.title, "Всё работает");
  assert.equal(s.top.sub, "Все 11 сервисов в норме");
  assert.equal(s.emergency, false);
});

test("только внимание: проблемные первыми", () => {
  const s = screen("problems");
  assert.equal(s.top.title, "Замечания у 6 сервисов");
  assert.equal(s.top.sub, "СКУД, КСО, Интернет, Касса, 2ГИС, AvaPass · остальные 5 без замечаний");
  assert.notEqual(s.pages[0][0].status, "ok");
});

test("один сбой: в шапке сервис и причина, он на первом экране", () => {
  const s = screen("down");
  assert.equal(s.top.title, "Сбой: Контроль СКУД");
  assert.match(s.top.sub, /^WW Almaty: 1 турникет offline · ещё 5/);
  assert.equal(s.pages[0][0].id, "access_control");
});

test("два сбоя: оба в шапке", () => {
  const s = screen("two");
  assert.equal(s.top.title, "Сбой: Контроль СКУД и КСО Парк");
  assert.equal(s.emergency, false);
});

test("связанные: причина первой, у зависимых подпись", () => {
  const s = screen("cascade");
  assert.equal(s.top.title, "Сбой: Big Data");
  assert.equal(s.top.sub, "Связанные сервисы: NPS рассылки, Мобильная касса");
  assert.equal(s.pages[0][0].id, "bigdata");
  const kassa = s.seq.find((x) => x.id === "mobile_kassa");
  assert.equal(kassa.because, "Связанный сбой: Big Data");
  assert.equal(s.seq.find((x) => x.id === "avapass").because, "");
  assert.equal(s.seq.find((x) => x.id === "smsc").because, "");
});

test("зависимый в норме не получает подпись", () => {
  const { payload } = demoPayload("allok");
  payload.services.find((x) => x.service_id === "bigdata").status = "down";
  const s = buildScreen(payload.services);
  assert.equal(s.seq.find((x) => x.id === "mobile_kassa").because, "");
  assert.equal(s.top.title, "Сбой: Big Data");
});

test("много сбоев и лежит всё: режим аварии, все на одном экране", () => {
  const m = screen("many");
  assert.equal(m.emergency, true);
  assert.equal(m.top.title, "Сбой у 5 сервисов");
  assert.equal(m.cards.length, 10);
  assert.equal(m.cards.at(-1).state, "В норме");
  assert.deepEqual(m.cards[0].lines.map((l) => l.park), ["WW Almaty, IW Almaty"]);
  const a = screen("all");
  assert.equal(a.top.title, "Сбой у всех 11 сервисов");
  assert.equal(a.wide, true);
  assert.equal(a.cols, 4);
});

test("нет связи: серая шапка со временем последних данных, без аварии", () => {
  const s = screen("offline");
  assert.equal(s.top.tone, "off");
  assert.equal(s.top.sub, "Показаны данные на 14:29, они могли устареть");
  assert.equal(s.emergency, false);
});

test("длинный список проблем сворачивается в «и ещё»", () => {
  const kso = screen("long").seq.find((x) => x.id === "kso_park");
  assert.equal(kso.issues.length, 3);
  assert.equal(kso.issues[2].text, "и ещё 3");
});

test("история СКУД: сегодня парой, прошлые дни только входами, отсутствие данных не подменяется нулём", () => {
  const skud = normalize(demoPayload("long").payload.services[0]);
  assert.equal(skud.rows[0].cells[6].text, "7191/1520");
  assert.equal(skud.rows[0].cells[0].text, "7020");
  assert.match(skud.rows[0].cells[0].fullText, /^7020\/\d+$/);
  assert.equal(skud.n, "57 556/12 188".replace(/ /g, "\u00a0"));
  const unavailable = normalize({
    service_id: "access_control", type: "park-table", status: "down",
    rows: [{ park: "Тестовый парк", values: [[7191, 1520], [null, null]] }],
  });
  assert.equal(unavailable.n, "—");
  assert.equal(unavailable.rows[0].cells[0].text, "7191");
  assert.equal(unavailable.rows[0].cells[1].text, "—");
});

test("карточка AvaPass сохраняет вторичную метрику и одинаковые по значению счётчики", () => {
  const s = normalize({
    service_id: "avapass", type: "app", status: "working", today: 0,
    secondaryValue: 43, metaLabel: "вчера", stats: [{ label: "на смене", value: "0" }],
  });
  assert.deepEqual(s.secondary, { label: "вчера", value: "43" });
  assert.equal(s.stats.length, 1);
});

test("пустые ячейки и проблема без текста", () => {
  const s = normalize({ service_id: "x", type: "app", name: "X", status: "down", checks: [{ label: "API", value: "offline", state: "down" }] });
  assert.equal(s.issues[0].text, "API: offline");
  const t = normalize({ service_id: "y", type: "park-table", name: "Y", status: "working", rows: [{ park: "P", values: [null, 3] }] });
  assert.equal(t.rows[0].cells[0].text, "—");
});

test("разбор текста проблемы", () => {
  assert.deepEqual(splitIssue("Water World: 1 турникет offline"), { park: "Water World", text: "1 турникет offline" });
  assert.deepEqual(splitIssue("5 отказов доступа за день"), { park: "", text: "5 отказов доступа за день" });
});

test("короткие названия парков в таблицах, проверках и сообщениях", () => {
  const parks = [
    ["Almaty Rock World", "RW Almaty"],
    ["Almaty Ice World", "IW Almaty"],
    ["Almaty Water World", "WW Almaty"],
    ["Almaty Magic Forest", "MF Almaty"],
    ["Astana Water World", "WW Astana"],
    ["Karaganda Rock World", "RW Karaganda"],
    ["Taraz Ice World", "IW Taraz"],
    ["Shymkent Ice World", "IW Shymkent"],
    ["Tashkent Rock World", "RW Tashkent"],
    ["Winter world Almaty", "IW Almaty"],
    ["water world ASTANA", "WW Astana"],
    ["New Adventure Park", "New Adventure Park"],
  ];
  const s = normalize({
    service_id: "test", type: "park-table", status: "down",
    rows: parks.map(([park]) => ({ park, values: [42] })),
    checks: parks.map(([label]) => ({ label, value: "online", state: "ok" })),
    issues: [{ tone: "down", text: "Water world Almaty и Winter world Shymkent: нет связи с Tashkent Rock World" }],
    stats: [{ label: "Almaty Magic Forest", value: "12" }],
  });
  assert.deepEqual(s.rows.map((r) => [r.park, r.parkLabel]), parks);
  assert.deepEqual(s.checks.map((c) => [c.label, c.displayLabel]), parks);
  assert.equal(s.n, String(parks.length * 42));
  assert.deepEqual(s.issues[0], { park: "WW Almaty и IW Shymkent", text: "нет связи с RW Tashkent", tone: "down" });
  assert.equal(s.stats[0].displayLabel, "MF Almaty");
  const fallback = normalize({
    service_id: "internet_lines", type: "app", status: "down",
    checks: [{ label: "Rock world Karaganda", value: "offline", state: "down" }],
  });
  assert.equal(fallback.issues[0].text, "RW Karaganda: offline");
});

test("метка «новое» и звук: только при ухудшении, не при первой загрузке", () => {
  const ok = [{ id: "a", status: "ok" }];
  const first = trackChanges({}, ok, 1000);
  assert.equal(first.newlyDown, false);
  const worse = trackChanges(first.map, [{ id: "a", status: "down" }], 2000);
  assert.equal(worse.newlyDown, true);
  assert.equal(worse.map.a.since, 2000);
  const same = trackChanges(worse.map, [{ id: "a", status: "down" }], 3000);
  assert.equal(same.newlyDown, false);
  assert.equal(same.map.a.since, 2000);
  const { payload } = demoPayload("down");
  const s = buildScreen(payload.services, { changes: { access_control: { since: 1000 } }, now: 1000 + NEW_FOR_MS - 1 });
  assert.equal(s.seq[0].isNew, true);
  const later = buildScreen(payload.services, { changes: { access_control: { since: 1000 } }, now: 1000 + NEW_FOR_MS + 1 });
  assert.equal(later.seq[0].isNew, false);
});

test("склонения", () => {
  assert.deepEqual([1, 2, 5, 11, 21, 22].map((n) => plural(n, "сервис", "сервиса", "сервисов")), ["сервис", "сервиса", "сервисов", "сервисов", "сервис", "сервиса"]);
});
