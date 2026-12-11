import { authFetch, getErrorMessage } from "./auth";

export async function fetchAnalyticsReport({ days = 30, preset = "all" } = {}) {
  const params = new URLSearchParams({
    days: String(days),
    preset,
  });
  const response = await authFetch(`/analytics/report?${params.toString()}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load analytics report"));
  }
  return response.json();
}

export async function exportAnalyticsCsv({ days = 30, preset = "all" } = {}) {
  const params = new URLSearchParams({
    days: String(days),
    preset,
  });
  const response = await authFetch(`/analytics/export?${params.toString()}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to export analytics CSV"));
  }
  const blob = await response.blob();
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `analytics_${preset}_${days}d.csv`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(url);
}
