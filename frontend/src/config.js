// API roots shared by the web clients; node --test has no import.meta.env, so it gets the defaults.

export const resolveApiBases = (env) => ({
  v1: env?.VITE_API_BASE_URL ?? '/api/v1',
  v2: env?.VITE_API_V2_BASE_URL ?? '/api/v2',
});

export const { v1: API_V1_BASE, v2: API_V2_BASE } = resolveApiBases(import.meta.env);
