import { apiBaseUrl, apiRequest } from "./apiClient.js";

function post(path, data) {
  return apiRequest(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export function avatarUrl(version) {
  return apiBaseUrl.replace(/\/$/, "") + "/users/me/avatar?v=" + encodeURIComponent(version);
}

export const portalApi = {
  login: (credentials) => post("/auth/session", credentials),
  logout: () => apiRequest("/auth/session", { method: "DELETE" }),
  profile: () => apiRequest("/users/me"),
  updateProfile: (data) => apiRequest("/users/me", {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  }),
  uploadAvatar: (file) => apiRequest("/users/me/avatar", {
    method: "PUT", headers: { "Content-Type": file.type }, body: file,
  }),
  removeAvatar: () => apiRequest("/users/me/avatar", { method: "DELETE" }),
  programs: (offset, limit, signal) => apiRequest(`/programs?offset=${offset}&limit=${limit}`, { signal }),
  createProgram: (data) => post("/programs", data),
};
