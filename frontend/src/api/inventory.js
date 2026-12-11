import { authFetch, getErrorMessage } from "./auth";

export async function fetchStockLevels(lowStockOnly = false) {
  const query = lowStockOnly ? "?low_stock_only=true" : "";
  const response = await authFetch(`/inventory/levels${query}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load stock levels"));
  }
  return response.json();
}

export async function fetchStockLedger(productId = null) {
  const query = productId ? `?product_id=${productId}` : "";
  const response = await authFetch(`/inventory/ledger${query}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load stock ledger"));
  }
  return response.json();
}

export async function createStockAdjustment(payload) {
  const response = await authFetch("/inventory/adjustments", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to record adjustment"));
  }
  return response.json();
}

export async function runReconciliation(fix = false) {
  const query = fix ? "?fix=true" : "";
  const response = await authFetch(`/inventory/reconcile${query}`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to run reconciliation"));
  }
  return response.json();
}
