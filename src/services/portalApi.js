import { apiRequest } from "./apiClient.js";

function post(path, data) {
  return apiRequest(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export const portalApi = {
  login: (credentials) => post("/auth/session", credentials),
  logout: () => apiRequest("/auth/session", { method: "DELETE" }),
  profile: () => apiRequest("/users/me"),
  programs: (offset, limit, signal) => apiRequest(`/programs?offset=${offset}&limit=${limit}`, { signal }),
  createProgram: (data) => post("/programs", data),
};
