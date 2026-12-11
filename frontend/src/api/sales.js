import { authFetch, getErrorMessage } from "./auth";

export async function fetchSales({ status = "", search = "" } = {}) {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (search) params.set("search", search);
  const qs = params.toString();
  const response = await authFetch(`/sales/${qs ? `?${qs}` : ""}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load sales"));
  }
  return response.json();
}

export async function fetchSaleDetail(saleId) {
  const response = await authFetch(`/sales/${saleId}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load sale detail"));
  }
  return response.json();
}

export async function createSale(payload) {
  const response = await authFetch("/sales/", {
    method: "POST",
    headers: payload.idempotency_key ? { "Idempotency-Key": payload.idempotency_key } : {},
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to record sale"));
  }
  return response.json();
}

export async function voidSale(saleId, reason) {
  const response = await authFetch(`/sales/${saleId}/void`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to void sale"));
  }
  return response.json();
}

export async function exportSalesCsv() {
  const response = await authFetch("/sales/export");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to export sales CSV"));
  }
  const blob = await response.blob();
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "sales_export.csv";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(url);
}
