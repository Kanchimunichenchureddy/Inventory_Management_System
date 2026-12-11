import { authFetch, getErrorMessage } from "./auth";

export async function fetchAuditLogs({ days = 30, action = "", entityType = "" } = {}) {
  const params = new URLSearchParams({ days: String(days) });
  if (action) params.set("action", action);
  if (entityType) params.set("entity_type", entityType);

  const response = await authFetch(`/audit/?${params.toString()}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load audit feed"));
  }
  return response.json();
}
