export const appConfig = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, ""),
  entraClientId: import.meta.env.VITE_ENTRA_CLIENT_ID || "",
  entraTenantId: import.meta.env.VITE_ENTRA_TENANT_ID || "common",
  ga4MeasurementId: import.meta.env.VITE_GA4_MEASUREMENT_ID || "G-6CL783VPE6",
};
