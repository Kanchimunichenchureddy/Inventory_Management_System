import { authFetch, getErrorMessage } from "./auth";

export async function fetchAnomalies(status = "all") {
  const query = status && status !== "all" ? `?status=${status}` : "";
  const response = await authFetch(`/anomalies/${query}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load anomalies"));
  }
  return response.json();
}

export async function runAnomalyDetection() {
  const response = await authFetch("/anomalies/detect", {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to run anomaly detection"));
  }
  return response.json();
}

export async function acknowledgeAnomaly(anomalyId) {
  const response = await authFetch(`/anomalies/${anomalyId}/acknowledge`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to acknowledge anomaly"));
  }
  return response.json();
}
