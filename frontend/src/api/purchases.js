import { authFetch, getErrorMessage } from "./auth";

export async function fetchPurchases() {
  const response = await authFetch("/purchases/");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load purchases"));
  }
  return response.json();
}

export async function createPurchase(payload) {
  const response = await authFetch("/purchases/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to record purchase"));
  }
  return response.json();
}

export async function receivePurchase(purchaseId) {
  const response = await authFetch(`/purchases/${purchaseId}/receive`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to receive purchase"));
  }
  return response.json();
}

export async function cancelPurchase(purchaseId) {
  const response = await authFetch(`/purchases/${purchaseId}/cancel`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to cancel purchase"));
  }
  return response.json();
}
