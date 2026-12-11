import { authFetch, getErrorMessage } from "./auth";

export async function fetchAiSummary() {
  const response = await authFetch("/ai_insights/summary");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load AI summary"));
  }
  return response.json();
}

export async function fetchConversations() {
  const response = await authFetch("/ai_insights/conversations");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load conversations"));
  }
  return response.json();
}

export async function createConversation(title = "Store Assistant") {
  const params = new URLSearchParams({ title });
  const response = await authFetch(`/ai_insights/conversations?${params.toString()}`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create conversation"));
  }
  return response.json();
}

export async function fetchAiInsights(conversationId = null) {
  const query = conversationId ? `?conversation_id=${conversationId}` : "";
  const response = await authFetch(`/ai_insights/${query}`);
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load AI insights"));
  }
  return response.json();
}

export async function askAiAssistant(payload) {
  const response = await authFetch("/ai_insights/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to generate AI insight"));
  }
  return response.json();
}

export async function deleteAiInsight(insightId) {
  const response = await authFetch(`/ai_insights/${insightId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to delete AI insight"));
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}
