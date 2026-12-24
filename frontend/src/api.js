const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

// Thrown when the API needs a signed-in user; the app then shows the login screen.
export class AuthRequiredError extends Error {
  constructor() {
    super("Требуется вход");
  }
}

function csrfToken() {
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

function apiRequest(path, { method = "GET", body, signal } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    headers["X-CSRFToken"] = csrfToken();
  }
  return fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    credentials: "same-origin",
    signal,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export async function fetchDashboard(signal) {
  const response = await apiRequest("/monitoring/dashboard/", { signal });
  if (response.status === 401 || response.status === 403) {
    throw new AuthRequiredError();
  }
  if (!response.ok) {
    throw new Error(`Dashboard request failed: ${response.status}`);
  }
  const payload = await response.json();
  if (!Array.isArray(payload?.services)) throw new Error("Invalid dashboard response");
  return payload;
}

export async function fetchSession(signal) {
  const response = await apiRequest("/auth/session/", { signal });
  if (!response.ok) {
    throw new Error(`Session request failed: ${response.status}`);
  }
  return response.json();
}

export async function login(username, password) {
  // Fetching the session first guarantees the csrftoken cookie exists.
  await fetchSession();
  const response = await apiRequest("/auth/login/", { method: "POST", body: { username, password } });
  if (response.status === 429) {
    throw new Error("Слишком много попыток входа. Подождите минуту.");
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(response.status === 400 ? payload.detail || "Неверный логин или пароль" : "Не удалось войти, попробуйте ещё раз");
  }
  return response.json();
}
