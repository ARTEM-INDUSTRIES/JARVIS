import { createRemoteJWKSet, jwtVerify } from "npm:jose@5.9.6";

const GOOGLE_ISSUERS = ["https://accounts.google.com", "accounts.google.com"];
const GOOGLE_JWKS = createRemoteJWKSet(
  new URL("https://www.googleapis.com/oauth2/v3/certs"),
);

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store, max-age=0",
      "Pragma": "no-cache",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

Deno.serve(async (request: Request) => {
  if (request.method !== "POST") {
    return json({ error: "method_not_allowed" }, 405);
  }

  const clientId = Deno.env.get("JARVIS_GOOGLE_CLIENT_ID");
  const ownerSub = Deno.env.get("JARVIS_OWNER_GOOGLE_SUB");
  if (!clientId || !ownerSub) {
    console.error("JARVIS auth server configuration is incomplete");
    return json({ error: "auth_unavailable" }, 503);
  }

  const authorization = request.headers.get("Authorization") ?? "";
  const match = authorization.match(/^Bearer ([^\s]+)$/);
  if (!match) return json({ error: "unauthorized" }, 401);

  try {
    const { payload } = await jwtVerify(match[1], GOOGLE_JWKS, {
      issuer: GOOGLE_ISSUERS,
      audience: clientId,
      algorithms: ["RS256"],
      clockTolerance: 5,
    });

    if (
      typeof payload.sub !== "string" ||
      payload.sub.length < 1 ||
      typeof payload.exp !== "number" ||
      payload.exp <= Math.floor(Date.now() / 1000)
    ) {
      return json({ error: "unauthorized" }, 401);
    }

    const role = payload.sub === ownerSub ? "OWNER" : "USER";
    return json({
      authenticated: true,
      role,
      subject: payload.sub,
      name: typeof payload.name === "string" ? payload.name : null,
      email: typeof payload.email === "string" ? payload.email : null,
      expires_at: payload.exp,
    });
  } catch {
    // Never log the bearer token or untrusted token claims.
    return json({ error: "invalid_identity_token" }, 401);
  }
});
