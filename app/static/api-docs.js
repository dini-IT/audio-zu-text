// SPDX-License-Identifier: AGPL-3.0-only
"use strict";

SwaggerUIBundle({
  url: document.getElementById("swagger-ui").dataset.specUrl,
  dom_id: "#swagger-ui",
  deepLinking: true,
  docExpansion: "list",
  defaultModelsExpandDepth: -1,
  displayRequestDuration: true,
  // Documentation and credentials stay on this installation.
  validatorUrl: null,
  queryConfigEnabled: false,
  persistAuthorization: false,
  withCredentials: false,
  requestInterceptor: (request) => {
    const target = new URL(request.url, window.location.href);
    if (target.origin !== window.location.origin) {
      throw new Error("API-Aufrufe sind nur an diese Domain erlaubt.");
    }
    request.credentials = "omit";
    return request;
  },
});
