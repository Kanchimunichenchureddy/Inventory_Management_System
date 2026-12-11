import { authFetch, getErrorMessage } from "./auth";

export async function fetchProducts(includeArchived = false) {
  const query = includeArchived ? "?include_archived=true" : "";
  const response = await authFetch(`/products/${query}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load products"));
  }
  return response.json();
}

export async function fetchProductCatalog({
  search = "",
  category = "",
  includeArchived = false,
  lowStockOnly = false,
  page = 1,
  pageSize = 10,
} = {}) {
  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (category) params.set("category", category);
  if (includeArchived) params.set("include_archived", "true");
  if (lowStockOnly) params.set("low_stock_only", "true");
  params.set("page", String(page));
  params.set("page_size", String(pageSize));

  const response = await authFetch(`/products/catalog?${params.toString()}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load product catalog"));
  }
  return response.json();
}

export async function createProduct(payload) {
  const response = await authFetch("/products/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create product"));
  }
  return response.json();
}

export async function updateProduct(productId, payload) {
  const response = await authFetch(`/products/${productId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to update product"));
  }
  return response.json();
}

export async function archiveProduct(productId) {
  const response = await authFetch(`/products/${productId}/archive`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to archive product"));
  }
  return response.json();
}

export async function restoreProduct(productId) {
  const response = await authFetch(`/products/${productId}/restore`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to restore product"));
  }
  return response.json();
}

export async function deleteProduct(productId) {
  const response = await authFetch(`/products/${productId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to delete product"));
  }
  return response.json();
}

export async function importProductsCsv(payload) {
  const response = await authFetch("/products/import", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to import CSV"));
  }
  return response.json();
}
