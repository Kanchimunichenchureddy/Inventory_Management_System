import { authFetch, getErrorMessage } from "./auth";

export async function fetchLatestForecast() {
  const response = await authFetch("/forecasts/latest");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load latest forecast"));
  }
  return response.json();
}

export async function fetchForecastAccuracy() {
  const response = await authFetch("/forecasts/accuracy");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load forecast accuracy"));
  }
  return response.json();
}

export async function runForecast(horizonDays = 7) {
  const response = await authFetch("/forecasts/run", {
    method: "POST",
    body: JSON.stringify({ horizon_days: horizonDays }),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to run demand forecast"));
  }
  return response.json();
}
