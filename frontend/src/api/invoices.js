import {
  authFetch,
  getActiveBusinessId,
  getErrorMessage,
  refreshAccessToken,
} from "./auth";

const API_BASE = import.meta.env.VITE_API_URL || "";

export async function fetchInvoices() {
  const response = await authFetch("/invoices/");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load invoices"));
  }
  return response.json();
}

export async function fetchInvoiceDetail(invoiceId) {
  const response = await authFetch(`/invoices/${invoiceId}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load invoice detail"));
  }
  return response.json();
}

export async function uploadInvoiceFile(fileOrBlob, filename) {
  const bizId = getActiveBusinessId();
  const headers = {
    "Content-Type": fileOrBlob.type || "text/plain",
    "X-Filename": filename || fileOrBlob.name || "invoice.txt",
    ...(bizId ? { "X-Business-Id": bizId } : {}),
  };

  let response = await fetch(`${API_BASE}/invoices/upload`, {
    method: "POST",
    credentials: "include",
    headers,
    body: fileOrBlob,
  });

  if (response.status === 401 && (await refreshAccessToken())) {
    response = await fetch(`${API_BASE}/invoices/upload`, {
      method: "POST",
      credentials: "include",
      headers,
      body: fileOrBlob,
    });
  }

  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to upload invoice"));
  }
  return response.json();
}

export async function retryInvoiceOcr(invoiceId, overrideText = null) {
  const response = await authFetch(`/invoices/${invoiceId}/retry`, {
    method: "POST",
    body: JSON.stringify(overrideText ? { override_text: overrideText } : {}),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to retry OCR"));
  }
  return response.json();
}

export async function confirmInvoiceDraft(invoiceId, payload) {
  const response = await authFetch(`/invoices/${invoiceId}/confirm`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to confirm invoice"));
  }
  return response.json();
}
