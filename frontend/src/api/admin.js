import { authFetch, getErrorMessage } from "./auth";

export async function fetchAdminOverview() {
  const response = await authFetch("/admin/overview");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load admin overview"));
  }
  return response.json();
}

export async function grantSupportAccess(payload) {
  const response = await authFetch("/admin/support-access", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to grant support access"));
  }
  return response.json();
}

export async function revokeSupportAccess(grantId) {
  const response = await authFetch(`/admin/support-access/${grantId}/revoke`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to revoke support access"));
  }
  return response.json();
}
