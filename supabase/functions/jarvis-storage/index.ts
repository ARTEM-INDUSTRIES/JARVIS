import { createRemoteJWKSet, jwtVerify } from "npm:jose@5.9.6";

const GOOGLE_ISSUERS = ["https://accounts.google.com", "accounts.google.com"];
const GOOGLE_JWKS = createRemoteJWKSet(new URL("https://www.googleapis.com/oauth2/v3/certs"));
const MAX_TEXT_BYTES = 1_000_000;

function reply(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store, max-age=0",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

function cleanObjectPath(value: unknown): string {
  if (typeof value !== "string" || value.length < 1 || value.length > 512) {
    throw new Error("invalid_path");
  }
  const parts = value.split("/");
  if (
    value.startsWith("/") || value.includes("\\") ||
    parts.some((part) => !part || part === "." || part === ".." ||
      part.startsWith(".") || !/^[\p{L}\p{N}_. -]+$/u.test(part))
  ) throw new Error("invalid_path");
  return parts.join("/");
}

async function requireOwner(request: Request) {
  const clientId = Deno.env.get("JARVIS_GOOGLE_CLIENT_ID");
  const ownerSub = Deno.env.get("JARVIS_OWNER_GOOGLE_SUB");
  if (!clientId || !ownerSub) throw new Error("server_not_configured");
  const match = (request.headers.get("Authorization") ?? "").match(/^Bearer ([^\s]+)$/);
  if (!match) throw new Error("unauthorized");
  const { payload } = await jwtVerify(match[1], GOOGLE_JWKS, {
    issuer: GOOGLE_ISSUERS,
    audience: clientId,
    algorithms: ["RS256"],
    clockTolerance: 5,
  });
  if (typeof payload.sub !== "string" || payload.sub !== ownerSub) {
    throw new Error("forbidden");
  }
  return payload.sub;
}

Deno.serve(async (request: Request) => {
  if (request.method !== "POST") return reply({ error: "method_not_allowed" }, 405);

  let subject: string;
  try {
    subject = await requireOwner(request);
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    const status = message === "forbidden" ? 403 :
      message === "server_not_configured" ? 503 : 401;
    return reply({ error: status === 403 ? "forbidden" :
      status === 503 ? "service_unavailable" : "unauthorized" }, status);
  }

  const projectUrl = Deno.env.get("SUPABASE_URL");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const bucket = Deno.env.get("JARVIS_STORAGE_BUCKET") || "jarvis-files";
  if (!projectUrl || !serviceKey) return reply({ error: "service_unavailable" }, 503);

  let input: Record<string, unknown>;
  try {
    input = await request.json();
  } catch {
    return reply({ error: "invalid_json" }, 400);
  }

  const action = input.action;
  if (!["write", "read", "list"].includes(String(action))) {
    return reply({ error: "unsupported_action" }, 400);
  }

  const base = projectUrl.replace(/\/$/, "") + "/storage/v1";
  const headers = { Authorization: "Bearer " + serviceKey, apikey: serviceKey };
  try {
    if (action === "write") {
      const path = cleanObjectPath(input.path);
      if (typeof input.content !== "string") return reply({ error: "invalid_content" }, 400);
      const bytes = new TextEncoder().encode(input.content);
      if (bytes.byteLength > MAX_TEXT_BYTES) return reply({ error: "file_too_large" }, 413);
      const response = await fetch(
        base + "/object/" + encodeURIComponent(bucket) + "/" + path.split("/").map(encodeURIComponent).join("/"),
        {
          method: "POST",
          headers: { ...headers, "Content-Type": "text/plain; charset=utf-8", "x-upsert": "false" },
          body: bytes,
        },
      );
      if (!response.ok) {
        const status = response.status === 409 ? 409 : 502;
        return reply({ error: status === 409 ? "already_exists" : "storage_write_failed" }, status);
      }
      return reply({ ok: true, action: "write", path, bytes: bytes.byteLength, owner: subject });
    }

    if (action === "read") {
      const path = cleanObjectPath(input.path);
      const response = await fetch(
        base + "/object/" + encodeURIComponent(bucket) + "/" + path.split("/").map(encodeURIComponent).join("/"),
        { headers },
      );
      if (!response.ok) return reply({ error: response.status === 404 ? "not_found" : "storage_read_failed" },
        response.status === 404 ? 404 : 502);
      const bytes = new Uint8Array(await response.arrayBuffer());
      if (bytes.byteLength > MAX_TEXT_BYTES) return reply({ error: "file_too_large" }, 413);
      return reply({ ok: true, action: "read", path, content: new TextDecoder().decode(bytes) });
    }

    const folder = input.path === "" || input.path === undefined ? "" : cleanObjectPath(input.path);
    const response = await fetch(base + "/object/list/" + encodeURIComponent(bucket), {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ prefix: folder, limit: 100, offset: 0, sortBy: { column: "name", order: "asc" } }),
    });
    if (!response.ok) return reply({ error: "storage_list_failed" }, 502);
    const objects = await response.json();
    // Return only names and object metadata; never expose storage credentials.
    return reply({ ok: true, action: "list", path: folder, objects });
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    return reply({ error: message === "invalid_path" ? "invalid_path" : "storage_operation_failed" },
      message === "invalid_path" ? 400 : 502);
  }
});
