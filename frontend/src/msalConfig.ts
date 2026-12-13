import { Configuration, LogLevel } from "@azure/msal-browser";
import { appConfig } from "./config";

export const msalConfig: Configuration = {
  auth: {
    clientId: appConfig.entraClientId || "00000000-0000-0000-0000-000000000000",
    authority: `https://login.microsoftonline.com/${appConfig.entraTenantId}`,
    redirectUri: `${window.location.origin}/`,
    postLogoutRedirectUri: `${window.location.origin}/`,
  },
  cache: {
    cacheLocation: "sessionStorage",
    storeAuthStateInCookie: false,
  },
  system: {
    loggerOptions: {
      logLevel: LogLevel.Warning,
    },
  },
};

export const loginRequest = {
  scopes: appConfig.entraClientId
    ? [`api://${appConfig.entraClientId}/access_as_user`, "openid", "profile", "email"]
    : ["openid", "profile", "email"],
};
