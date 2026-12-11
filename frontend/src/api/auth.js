const API_BASE = import.meta.env.VITE_API_URL || "";
const ACTIVE_BUSINESS_KEY = "grocery_ai_business_id";

let refreshPromise = null;

export function getActiveBusinessId() {
  return localStorage.getItem(ACTIVE_BUSINESS_KEY);
}

export function setActiveBusinessId(businessId) {
  if (businessId === null || businessId === undefined || businessId === "") {
    localStorage.removeItem(ACTIVE_BUSINESS_KEY);
  } else {
    localStorage.setItem(ACTIVE_BUSINESS_KEY, String(businessId));
  }
}

export function clearSessionState() {
  localStorage.removeItem(ACTIVE_BUSINESS_KEY);
}

export function getAuthHeaders() {
  const businessId = getActiveBusinessId();
  return {
    "Content-Type": "application/json",
    ...(businessId ? { "X-Business-Id": businessId } : {}),
  };
}

export async function getErrorMessage(response, fallback = "Request failed") {
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") {
      return data.detail;
    }
    if (Array.isArray(data?.detail)) {
      return data.detail
        .map((err) => {
          const loc = Array.isArray(err.loc) ? err.loc.slice(1).join(".") : "field";
          return `${loc}: ${err.msg}`;
        })
        .join("; ");
    }
    return fallback;
  } catch {
    return `${fallback} (HTTP ${response.status})`;
  }
}

/**
 * Single-flight cookie refresh: concurrent 401 responses share one /auth/refresh call.
 * Tokens are stored exclusively in HttpOnly cookies managed by the backend.
 */
export async function refreshAccessToken() {
  if (refreshPromise) {
    return refreshPromise;
  }

  refreshPromise = (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      if (!response.ok) {
        clearSessionState();
        return false;
      }
      return true;
    } catch {
      clearSessionState();
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

/**
 * Cookie-authenticated fetch wrapper with automatic 401 -> silent refresh -> retry once.
 */
export async function authFetch(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      ...getAuthHeaders(),
      ...(options.headers || {}),
    },
  });

  if (response.status !== 401) {
    return response;
  }

  const refreshed = await refreshAccessToken();
  if (!refreshed) {
    return response;
  }

  return fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      ...getAuthHeaders(),
      ...(options.headers || {}),
    },
  });
}

export async function registerUser(payload) {
  const response = await fetch(`${API_BASE}/auth/register`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Registration failed"));
  }
  return response.json();
}

export async function loginUser(payload) {
  const response = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Login failed"));
  }
  return response.json();
}

export async function getCurrentUser() {
  const response = await authFetch("/auth/me");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load user profile"));
  }
  return response.json();
}

export async function forgotPassword(payload) {
  const response = await fetch(`${API_BASE}/auth/forgot-password`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to request password reset"));
  }
  return response.json();
}

export async function resetPassword(payload) {
  const response = await fetch(`${API_BASE}/auth/reset-password`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to reset password"));
  }
  return response.json();
}

export async function logoutUser() {
  clearSessionState();
  try {
    await fetch(`${API_BASE}/auth/logout`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
  } catch {
    // Session cookies cleared server-side on logout
  }
}
