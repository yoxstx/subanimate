/* SUBANIMATIONS Cloudflare Worker
 *
 * Serves the static website from the assets binding and proxies the parts that
 * need the Python + ffmpeg + SQLite backend to API_ORIGIN:
 *   /api/*    accounts, stories, renders, editor, plugin linking
 *   /media/*  rendered videos, posters, stems and editor audio
 *   /v/*      public watch pages for finished videos
 *
 * Set API_ORIGIN in Cloudflare (Settings -> Variables and Secrets), for
 * example https://subanimations-api.up.railway.app. Without it the static
 * site still loads, and the API returns a clear 503 JSON message instead of
 * Cloudflare's empty 404.
 */

const PROXY_PREFIXES = ["/api/", "/media/", "/v/"];
const LEGAL_PAGES = new Set(["terms", "privacy", "refunds", "press"]);
const ANCHOR_PAGES = new Set(["get", "account", "pricing"]);

function jsonError(message, status) {
  return new Response(JSON.stringify({ error: message }), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

function normaliseOrigin(value) {
  const origin = String(value || "").trim().replace(/\/+$/, "");
  if (!origin || /YOUR[-_]?BACKEND/i.test(origin)) return "";
  try {
    const parsed = new URL(origin);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return "";
    return parsed.origin;
  } catch (_err) {
    return "";
  }
}

async function proxyToBackend(request, env, url, origin) {
  if (!origin) {
    return jsonError(
      "The online account and render server is not connected yet. Set API_ORIGIN on the Cloudflare Worker to the deployed backend URL.",
      503
    );
  }

  const target = new URL(url.pathname + url.search, origin + "/");
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.set("X-Forwarded-Host", url.host);
  headers.set("X-Forwarded-Proto", url.protocol.replace(":", ""));

  const init = {
    method: request.method,
    headers,
    redirect: "manual",
  };
  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = request.body;
  }

  let upstream;
  try {
    upstream = await fetch(target.toString(), init);
  } catch (_err) {
    return jsonError(
      "The online account and render server could not be reached. Try again in a moment.",
      502
    );
  }

  const responseHeaders = new Headers(upstream.headers);
  const location = responseHeaders.get("location");
  if (location) {
    try {
      const redirect = new URL(location, target);
      if (redirect.origin === origin) {
        responseHeaders.set(
          "location",
          url.origin + redirect.pathname + redirect.search + redirect.hash
        );
      }
    } catch (_err) {
      /* leave the upstream Location header untouched */
    }
  }

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    const name = path.length > 1 ? path.slice(1) : "";

    if (PROXY_PREFIXES.some((prefix) => path.startsWith(prefix))) {
      return proxyToBackend(request, env, url, normaliseOrigin(env.API_ORIGIN));
    }

    // Legal pages are real static files under /legal in the repository.
    if (LEGAL_PAGES.has(name)) {
      const assetUrl = new URL("/legal/" + name, url);
      return env.ASSETS.fetch(new Request(assetUrl.toString(), request));
    }

    // These Flask routes were just anchors into the home page.
    if (ANCHOR_PAGES.has(name)) {
      return Response.redirect(url.origin + "/#" + name, 302);
    }

    return env.ASSETS.fetch(request);
  },
};
