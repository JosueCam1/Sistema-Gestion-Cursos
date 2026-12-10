import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const proxy = {
    "/api/v1": {
      target: env.API_PROXY_TARGET || "http://127.0.0.1:8000",
    },
  };
  return { cacheDir: "node_modules/.vite-portal", server: { proxy }, preview: { proxy } };
});
