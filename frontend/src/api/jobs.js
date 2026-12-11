import { authFetch, getErrorMessage } from "./auth";

export async function fetchJobs() {
  const response = await authFetch("/jobs/");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load background jobs"));
  }
  return response.json();
}

export async function enqueueJob(payload) {
  const response = await authFetch("/jobs/enqueue", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to enqueue job"));
  }
  return response.json();
}

export async function retryJob(jobId) {
  const response = await authFetch(`/jobs/${jobId}/retry`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to retry job"));
  }
  return response.json();
}

export async function fetchNotifications() {
  const response = await authFetch("/jobs/notifications");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load notifications"));
  }
  return response.json();
}

export async function markNotificationRead(notifId) {
  const response = await authFetch(`/jobs/notifications/${notifId}/read`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to mark notification read"));
  }
  return response.json();
}
