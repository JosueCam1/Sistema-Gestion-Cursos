import { apiRequest } from "./apiClient.js";

export function whatsappPilotRequest(path, method = "GET", data) {
  return apiRequest(`/whatsapp/pilot${path}`, {
    method,
    ...(data && {
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),
  });
}
