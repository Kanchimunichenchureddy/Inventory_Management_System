import {
  authFetch,
  getActiveBusinessId,
  getErrorMessage,
  refreshAccessToken,
} from "./auth";

const API_BASE = import.meta.env.VITE_API_URL || "";

export async function fetchExpenseCategories() {
  const response = await authFetch("/expenses/categories");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load expense categories"));
  }
  return response.json();
}

export async function createExpenseCategory(name) {
  const response = await authFetch("/expenses/categories", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create expense category"));
  }
  return response.json();
}

export async function fetchExpenses({ startDate = "", endDate = "", category = "" } = {}) {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  if (category) params.set("category", category);
  const qs = params.toString();
  const response = await authFetch(`/expenses/${qs ? `?${qs}` : ""}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load expenses"));
  }
  return response.json();
}

export async function createExpense(payload) {
  const response = await authFetch("/expenses/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to record expense"));
  }
  return response.json();
}

export async function uploadExpenseReceipt(expenseId, file) {
  const bizId = getActiveBusinessId();
  const headers = {
    "Content-Type": file.type || "application/octet-stream",
    "X-Filename": file.name || "receipt.png",
    ...(bizId ? { "X-Business-Id": bizId } : {}),
  };

  let response = await fetch(`${API_BASE}/expenses/${expenseId}/receipt`, {
    method: "POST",
    credentials: "include",
    headers,
    body: file,
  });

  if (response.status === 401 && (await refreshAccessToken())) {
    response = await fetch(`${API_BASE}/expenses/${expenseId}/receipt`, {
      method: "POST",
      credentials: "include",
      headers,
      body: file,
    });
  }

  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to upload receipt"));
  }
  return response.json();
}

export async function openExpenseReceipt(expenseId) {
  const response = await authFetch(`/expenses/${expenseId}/receipt`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to fetch receipt"));
  }
  const blob = await response.blob();
  const url = window.URL.createObjectURL(blob);
  window.open(url, "_blank", "noopener,noreferrer");
}

export async function deleteExpense(expenseId) {
  const response = await authFetch(`/expenses/${expenseId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to delete expense"));
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}
