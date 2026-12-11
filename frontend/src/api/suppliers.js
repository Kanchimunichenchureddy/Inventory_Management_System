import { authFetch, getErrorMessage } from "./auth";

export async function fetchSuppliers() {
  const response = await authFetch("/suppliers/");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load suppliers"));
  }
  return response.json();
}

export async function createSupplier(payload) {
  const response = await authFetch("/suppliers/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create supplier"));
  }
  return response.json();
}

export async function paySupplier(supplierId, amount) {
  const response = await authFetch(`/suppliers/${supplierId}/pay`, {
    method: "POST",
    body: JSON.stringify({ amount }),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to record supplier payment"));
  }
  return response.json();
}

export async function deleteSupplier(supplierId) {
  const response = await authFetch(`/suppliers/${supplierId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to delete supplier"));
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}
