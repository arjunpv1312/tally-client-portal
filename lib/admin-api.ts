import "server-only";

import type { SupabaseClient } from "@supabase/supabase-js";
import { getAdminSupabase } from "@/lib/supabase-admin";

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_ADMIN_JSON_BYTES = 64 * 1024;

export type AdminAction =
  | "admin_user_created"
  | "admin_user_deleted"
  | "admin_access_revoked";

export type AdminContext = {
  adminUserId: string;
  supabase: SupabaseClient;
};

export function isValidUuid(value: string): boolean {
  return UUID_PATTERN.test(value);
}

export function jsonError(error: string, status: number): Response {
  return Response.json({ success: false, error }, { status });
}

export function logAndJsonError(
  context: string,
  clientMessage: string,
  status: number,
  error?: unknown,
): Response {
  if (error !== undefined) {
    const detail = error instanceof Error ? error.message : String(error);
    console.error(`[admin-api] ${context}: ${detail}`);
  } else {
    console.error(`[admin-api] ${context}`);
  }
  return jsonError(clientMessage, status);
}

export async function parseJsonObject(
  request: Request,
): Promise<
  { ok: true; body: Record<string, unknown> } | { ok: false; response: Response }
> {
  const contentLengthHeader = request.headers.get("content-length");
  if (contentLengthHeader) {
    const contentLength = Number(contentLengthHeader);
    if (Number.isFinite(contentLength) && contentLength > MAX_ADMIN_JSON_BYTES) {
      return {
        ok: false,
        response: jsonError("Request body is too large.", 413),
      };
    }
  }

  let rawText: string;
  try {
    rawText = await request.text();
  } catch {
    return {
      ok: false,
      response: jsonError("Unable to read request body.", 400),
    };
  }

  if (Buffer.byteLength(rawText, "utf8") > MAX_ADMIN_JSON_BYTES) {
    return {
      ok: false,
      response: jsonError("Request body is too large.", 413),
    };
  }

  let parsedBody: unknown;
  try {
    parsedBody = JSON.parse(rawText);
  } catch {
    return {
      ok: false,
      response: jsonError("Request body must be valid JSON.", 400),
    };
  }

  if (!parsedBody || typeof parsedBody !== "object" || Array.isArray(parsedBody)) {
    return {
      ok: false,
      response: jsonError("Request body must be a JSON object.", 400),
    };
  }

  return { ok: true, body: parsedBody as Record<string, unknown> };
}

export async function requireAdminContext(
  request: Request,
): Promise<{ ok: true; context: AdminContext } | { ok: false; response: Response }> {
  const authorization = request.headers.get("authorization");
  const accessToken = authorization?.match(/^Bearer\s+(.+)$/i)?.[1]?.trim();
  if (!accessToken) {
    return { ok: false, response: jsonError("Authentication required.", 401) };
  }

  const supabase = getAdminSupabase();

  const { data: authData, error: authError } =
    await supabase.auth.getUser(accessToken);
  if (authError || !authData.user) {
    return {
      ok: false,
      response: jsonError("Your session is invalid or expired.", 401),
    };
  }

  const { data: adminProfile, error: profileLookupError } = await supabase
    .from("profiles")
    .select("role")
    .eq("id", authData.user.id)
    .returns<{ role: string }[]>()
    .maybeSingle();

  if (profileLookupError) {
    return {
      ok: false,
      response: logAndJsonError(
        "verify admin profile",
        "Unable to verify administrator access.",
        500,
        profileLookupError.message,
      ),
    };
  }

  if (adminProfile?.role !== "admin") {
    return {
      ok: false,
      response: jsonError("Administrator access required.", 403),
    };
  }

  return {
    ok: true,
    context: {
      adminUserId: authData.user.id,
      supabase,
    },
  };
}

export async function recordAdminAuditLog(
  supabase: SupabaseClient,
  entry: {
    actorId: string;
    action: AdminAction;
    entityType: "user" | "company_assignment";
    entityId: string | null;
    details: Record<string, unknown>;
  },
): Promise<void> {
  try {
    const { error } = await supabase.from("audit_logs").insert({
      actor_id: entry.actorId,
      action: entry.action,
      entity_type: entry.entityType,
      entity_id: entry.entityId,
      details: entry.details,
    });
    if (error) {
      console.error(
        `[admin-api] Failed to record audit log (${entry.action}): ${error.message}`,
      );
    }
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    console.error(
      `[admin-api] Failed to record audit log (${entry.action}): ${detail}`,
    );
  }
}
