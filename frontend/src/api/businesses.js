import { authFetch, getErrorMessage } from "./auth";

export async function fetchMyBusinesses() {
  const response = await authFetch("/businesses/");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load businesses"));
  }
  return response.json();
}

export async function onboardBusiness(payload) {
  const response = await authFetch("/businesses/onboard", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create store"));
  }
  return response.json();
}

export async function fetchCurrentBusiness() {
  const response = await authFetch("/businesses/current");
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to load active store"));
  }
  return response.json();
}

export async function updateCurrentBusiness(payload) {
  const response = await authFetch("/businesses/current", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to update store settings"));
  }
  return response.json();
}

export async function createInvitation(payload) {
  const response = await authFetch("/businesses/current/invitations", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create invitation"));
  }
  return response.json();
}

export async function acceptInvitation(payload) {
  const response = await authFetch("/businesses/invitations/accept", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to accept invitation"));
  }
  return response.json();
}

export async function updateMemberRole(memberId, payload) {
  const response = await authFetch(`/businesses/current/members/${memberId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to update member role"));
  }
  return response.json();
}

export async function createMemberAccount(payload) {
  const response = await authFetch("/businesses/current/members/create", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to create team member account"));
  }
  return response.json();
}

export async function removeMember(memberId) {
  const response = await authFetch(`/businesses/current/members/${memberId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await getErrorMessage(response, "Failed to remove member"));
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}
