import { appConfig } from "./config";

declare global {
  interface Window {
    dataLayer: unknown[];
    gtag: (...args: unknown[]) => void;
  }
}

let initialized = false;

export function initAnalytics(): void {
  const measurementId = appConfig.ga4MeasurementId;
  if (!measurementId || initialized || typeof window === "undefined") {
    return;
  }
  initialized = true;

  window.dataLayer = window.dataLayer || [];
  // GA4 gtag.js requires pushing the native `arguments` object, not an Array
  window.gtag = function gtag() {
    // eslint-disable-next-line prefer-rest-params
    window.dataLayer.push(arguments);
  };

  const script = document.createElement("script");
  script.async = true;
  script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(measurementId)}`;
  document.head.appendChild(script);

  window.gtag("js", new Date());
  window.gtag("config", measurementId, {
    send_page_view: true,
  });
}

export function trackCreateStudyItem(course: string, hasDueDate: boolean): void {
  if (typeof window !== "undefined" && typeof window.gtag === "function") {
    window.gtag("event", "create_study_item", {
      course,
      has_due_date: hasDueDate,
    });
  }
}
