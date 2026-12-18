// Примерные данные для показа ситуаций: адрес ?demo=имя. Цифры выдуманы, сервисы и поля как у настоящих опросчиков.
// Грузится отдельным файлом только в демо-режиме, на обычный экран не влияет.

const PARKS = ["Almaty Rock World", "Almaty Ice World", "Almaty Water World", "Almaty Magic Forest", "Astana Water World", "Karaganda Rock World", "Taraz Ice World", "Shymkent Ice World"];
const W = "warning";
const rows = (v, st = {}) => PARKS.map((park, i) => ({ park, values: v[i], states: st[i] || {} }));

function base() {
  return [
    { service_id: "access_control", type: "park-table", name: "Контроль СКУД", unit: "вход/выход", status: W,
      rows: rows([[320, 335, 342, 350, 360, 368, [380, 379]], [270, 278, 286, 296, 302, 306, [304, 301]], [380, 402, 410, 424, 418, 430, [410, 402]], [120, 110, 112, 110, 125, 106, [146, 140]], [240, 252, 260, 266, 275, 281, [289, 280]], [210, 218, 225, 232, 240, 246, [251, 249]], [150, 154, 160, 166, 170, 173, [176, 170]], [195, 200, 207, 214, 218, 220, [222, 215]]].map((r) => r.map((v) => (Array.isArray(v) ? v : [v, v - 3]))), { 2: { 6: "warn" } }),
      issues: [{ tone: "warn", text: "Almaty Water World: 1 турникет offline" }, { tone: "warn", text: "5 отказов доступа за день" }] },
    { service_id: "kso_park", type: "park-table", name: "КСО Парк", unit: "чеков", status: W,
      rows: rows([[74, 76, 82, 80, 76, 84, 86], [61, 65, 62, 68, 44, 70, 42], [88, 91, 94, 100, 98, 104, 103], [63, 64, 64, 70, 82, 60, 89], [66, 68, 70, 72, 80, 81, 73], [58, 61, 63, 64, 68, 71, 67], [43, 45, 48, 52, 56, 58, 55], [49, 52, 55, 58, 61, 64, 61]], { 1: { 4: "warn", 6: "warn" }, 2: { 6: "warn" } }),
      issues: [{ tone: "warn", text: "Almaty Ice World: 2 кассы на повторной синхронизации" }, { tone: "warn", text: "Almaty Water World: 3 ошибки фискального ответа" }] },
    { service_id: "restaurant_qr", type: "park-table", name: "Рестораны QR", unit: "заходов", status: "working",
      rows: rows([[48, 52, 56, 54, 59, 57, 68], [39, 42, 46, 44, 47, 49, 54], [61, 64, 66, 65, 67, 70, 82], [30, 32, 34, 33, 32, 28, 41], [51, 53, 55, 56, 58, 61, 57], [44, 45, 46, 48, 50, 47, 49], [31, 33, 34, 35, 36, 37, 36], [39, 41, 42, 43, 45, 46, 44]]),
      issues: [{ tone: "ok", text: "QR открывается во всех парках" }] },
    { service_id: "nps", type: "park-table", name: "NPS рассылки", unit: "пришло/ответили", status: "working",
      rows: rows([[38, 42, 40, 45, 41, 44, [48, 15]], [30, 31, 33, 32, 30, 34, [35, 11]], [44, 46, 47, 45, 48, 46, [50, 17]], [52, 55, 53, 57, 54, 56, [58, 21]], [36, 37, 38, 39, 37, 40, [41, 14]], [39, 40, 41, 40, 42, 41, [43, 14]], [18, 19, 20, 19, 20, 21, [20, 0]], [25, 26, 25, 27, 26, 28, [27, 8]]].map((r) => r.map((v) => (Array.isArray(v) ? v : [v, Math.round(v / 3)])))),
      issues: [{ tone: "ok", text: "BigData: NPS получен по 8 паркам" }] },
    { service_id: "internet_lines", type: "app", name: "Линии провайдеров", unit: "из 7 линий online", status: W, today: 7,
      stats: [{ label: "линии online", value: "7/7", tone: "ok" }, { label: "локации работают", value: "4/4", tone: "ok" }, { label: "доступность 24ч", value: "96.50%", tone: "warn" }],
      checks: [{ label: "Water world Almaty", value: "1/1 online", state: "ok" }, { label: "Winter world Almaty", value: "2/2 online", state: "ok" }, { label: "Water world Astana", value: "2/2 online", state: "ok" }, { label: "Magic forest Almaty", value: "2/2 · 87.9%", state: "warn" }],
      issues: [{ tone: "warn", text: "Magic forest Almaty: доступность каналов за период ниже 99%" }] },
    { service_id: "mobile_kassa", type: "app", name: "Мобильное приложение Касса", unit: "чеков", status: W, today: 156,
      stats: [{ label: "сумма чеков", value: "1.4M" }, { label: "средний чек", value: "9 000" }, { label: "фискализация", value: "155/156", tone: "warn" }],
      checks: [{ label: "Payment API", value: "online", state: "ok" }, { label: "BigData", value: "online", state: "ok" }, { label: "Фискализация", value: "1 без чека", state: "warn" }],
      issues: [{ tone: "warn", text: "1 оплата без фискального чека сегодня" }] },
    { service_id: "gis_reviews", type: "app", name: "Отзывы 2ГИС", unit: "отзывов", status: W, today: 18,
      stats: [{ label: "рейтинг 7д", value: "4.6" }, { label: "негатив 7д", value: "3", tone: "warn" }, { label: "не обработано", value: "2", tone: "warn" }],
      checks: [{ label: "Bitrix24 API", value: "online", state: "ok" }, { label: "2ГИС", value: "14", state: "ok" }, { label: "Яндекс", value: "4", state: "ok" }],
      issues: [{ tone: "warn", text: "2 новых отзыва ждут обработки" }] },
    { service_id: "avapass", type: "app", name: "AvaPass", unit: "регистраций", status: W, today: 37,
      stats: [{ label: "активные паспорта", value: "1 284" }, { label: "на смене", value: "6" }, { label: "не в BigData", value: "0" }],
      checks: [{ label: "Health-check", value: "online", state: "ok" }, { label: "Смены прошлых дней", value: "1 открыта", state: "warn" }],
      issues: [{ tone: "warn", text: "Незакрытые смены прошлых дней: 1" }] },
    { service_id: "mobile_app", type: "app", name: "Avatariya МП", unit: "чеков", status: "working", today: 210,
      stats: [{ label: "сумма KZ, ₸", value: "1.89M" }, { label: "средний чек, ₸", value: "9 000" }, { label: "награды", value: "64" }],
      checks: [{ label: "Mobile API", value: "online", state: "ok" }, { label: "Фискализация", value: "208 сегодня", state: "ok" }, { label: "Активные парки", value: "8", state: "ok" }] },
    { service_id: "smsc", type: "app", name: "SMSC KZ / UZ", unit: "шлюза online", status: "working", today: 2,
      stats: [{ label: "баланс KZ, ₸", value: "12 400" }, { label: "latency KZ", value: "180 мс" }, { label: "latency UZ", value: "240 мс" }],
      checks: [{ label: "SMSC.kz API", value: "online", state: "ok" }, { label: "Баланс KZ", value: "норма", state: "ok" }, { label: "Play Mobile UZ", value: "online", state: "ok" }] },
    { service_id: "bigdata", type: "app", name: "Big Data", unit: "заказов", status: "working", today: 1240,
      stats: [{ label: "дней с данными", value: "7/7" }, { label: "latency API", value: "180 мс" }, { label: "свежесть", value: "2 мин" }],
      checks: [{ label: "BigData API", value: "online", state: "ok" }, { label: "Свежесть заказов", value: "2 мин", state: "ok" }, { label: "Данные за 7 дней", value: "7", state: "ok" }] },
  ];
}

const BD_DOWN = { status: "down", issues: [{ tone: "down", text: "BigData API не отвечает 38 мин" }],
  stats: [{ label: "дней с данными", value: "6/7", tone: "warn" }, { label: "latency API", value: "—", tone: "warn" }, { label: "свежесть", value: "38 мин", tone: "warn" }],
  checks: [{ label: "BigData API", value: "offline", state: "down" }, { label: "Свежесть заказов", value: "38 мин", state: "warn" }, { label: "Данные за 7 дней", value: "6", state: "warn" }] };
const DEPS = {
  mobile_kassa: { status: "down", issues: [{ tone: "down", text: "BigData не отвечает, чеки не подтверждаются" }],
    checks: [{ label: "Payment API", value: "online", state: "ok" }, { label: "BigData", value: "offline", state: "down" }, { label: "Фискализация", value: "нет данных", state: "no_data" }] },
  nps: { status: "no_data", issues: [{ tone: "warn", text: "BigData NPS не отвечает, ответы за сегодня не получены" }] },
  avapass: { status: W, issues: [{ tone: "warn", text: "37 паспортов не ушли в BigData" }],
    stats: [{ label: "активные паспорта", value: "1 284" }, { label: "на смене", value: "6" }, { label: "не в BigData", value: "37", tone: "warn" }],
    checks: [{ label: "Health-check", value: "online", state: "ok" }, { label: "Синхронизация с BigData", value: "37 ждут", state: "warn" }] },
};
const SKUD_DOWN = { status: "down", issues: [{ tone: "down", text: "Almaty Water World: 1 турникет offline" }, { tone: "warn", text: "5 отказов доступа за день" }] };
const allOk = (s) => ({ ...s, status: "working", issues: s.type === "park-table" ? [{ tone: "ok", text: "Данные получены по всем паркам" }] : [],
  stats: (s.stats || []).map((x) => ({ ...x, tone: "" })), checks: (s.checks || []).map((c) => ({ ...c, state: "ok" })),
  rows: (s.rows || []).map((r) => ({ ...r, states: {} })) });

export const SCENARIOS = {
  allok: { title: "Всё работает", patch: (S) => S.map(allOk) },
  problems: { title: "Только «внимание»", patch: (S) => S },
  down: { title: "Один сбой", patch: (S) => S, then: { access_control: SKUD_DOWN } },
  two: { title: "Два сбоя", patch: (S) => S, then: { access_control: SKUD_DOWN, kso_park: { status: "down", issues: [{ tone: "down", text: "Almaty Ice World: кассы не на связи" }, { tone: "warn", text: "Almaty Water World: 3 ошибки фискального ответа" }] } } },
  cascade: { title: "Сломались связанные", patch: (S) => S.map(allOk), then: { bigdata: BD_DOWN, ...DEPS } },
  stale: { title: "Данные устарели", patch: (S) => S, then: { kso_park: { status: "no_data", issues: [{ tone: "warn", text: "Данные устарели; показан последний сохранённый результат." }, { tone: "warn", text: "Almaty Ice World: 2 кассы на повторной синхронизации" }, { tone: "warn", text: "Almaty Water World: 3 ошибки фискального ответа" }] } } },
  long: { title: "Длинные тексты, большие числа", patch: (S) => S, then: {
    access_control: {
      rows: rows(PARKS.map((_, i) => [[7020, 1488], [7105, 1503], [6990, 1450], [7210, 1510], [7150, 1500], [7080, 1490], [7191 + i, 1520 + i]])),
    },
    kso_park: { issues: [
      { tone: "warn", text: "Karaganda Rock World: 4 кассы на повторной синхронизации с сервером фискализации больше часа" },
      { tone: "warn", text: "Almaty Water World: 3 ошибки фискального ответа" }, { tone: "warn", text: "Astana Water World: касса 2 не отвечает" },
      { tone: "warn", text: "Shymkent Ice World: касса 1 без смены" }, { tone: "warn", text: "Taraz Ice World: нет чеков 2 часа" }] },
    avapass: { checks: [{ label: "Health-check", value: "online", state: "ok" }, { label: "Синхронизация смен прошлых дней с BigData", value: "12 открыто", state: "warn" }] } } },
  many: { title: "Много сбоев (5)", patch: (S) => S, then: { bigdata: BD_DOWN, ...DEPS, access_control: { status: "down", issues: [{ tone: "down", text: "Almaty Water World: турникеты не на связи" }, { tone: "down", text: "Almaty Ice World: турникеты не на связи" }] },
    kso_park: { status: "down", issues: [{ tone: "down", text: "Almaty Water World: кассы не на связи" }, { tone: "down", text: "Almaty Ice World: кассы не на связи" }] },
    internet_lines: { status: "down", issues: [{ tone: "down", text: "Water world Almaty и Winter world Almaty без интернета" }] },
    restaurant_qr: { status: W, issues: [{ tone: "warn", text: "Almaty Water World: нет заходов 40 мин" }] } } },
  all: { title: "Лежит всё", patch: (S) => S.map((s) => ({ ...s, status: "down", issues: [{ tone: "down", text: "источник не отвечает" }], checks: (s.checks || []).map((c) => ({ ...c, value: "нет ответа", state: "down" })) })) },
  offline: { title: "Нет связи с сервером", patch: (S) => S, offline: true },
};

export function demoPayload(name) {
  const sc = SCENARIOS[name] || SCENARIOS.problems;
  const services = sc.patch(base()).map((s) => (sc.then?.[s.service_id] ? { ...s, ...sc.then[s.service_id] } : s));
  const day = new Date();
  const labels = Array.from({ length: 7 }, (_, i) => new Date(day.getTime() - (6 - i) * 864e5).toISOString().slice(0, 10));
  return { payload: { generated_at: day.toISOString(), date_labels: labels, refresh_interval_seconds: 45, services }, offline: !!sc.offline };
}
