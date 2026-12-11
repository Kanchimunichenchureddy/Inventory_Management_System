import { authFetch, getErrorMessage } from "./auth";

export async function fetchDashboardSummary({ days = 30, startDate = "", endDate = "" } = {}) {
  const params = new URLSearchParams();
  if (startDate && endDate) {
    params.set("start_date", startDate);
    params.set("end_date", endDate);
  } else {
    params.set("days", String(days));
  }
  const response = await authFetch(`/dashboard/summary?${params.toString()}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load dashboard summary"));
  }
  return response.json();
}
