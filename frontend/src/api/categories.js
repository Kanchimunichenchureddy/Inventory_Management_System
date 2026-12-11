import { authFetch, getErrorMessage } from "./auth";

export async function fetchCategories() {
  const response = await authFetch("/categories/");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load categories"));
  }
  return response.json();
}

export async function fetchCategoryTree() {
  const response = await authFetch("/categories/tree");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load category tree"));
  }
  return response.json();
}

export async function createCategory(payload) {
  const response = await authFetch("/categories/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create category"));
  }
  return response.json();
}

export async function deleteCategory(categoryId) {
  const response = await authFetch(`/categories/${categoryId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to delete category"));
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}
