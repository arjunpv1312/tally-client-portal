import "server-only";

import {
  isValidUuid,
  jsonError,
  logAndJsonError,
  parseJsonObject,
  recordAdminAuditLog,
  requireAdminContext,
} from "@/lib/admin-api";

type RevokeAccessRequest = {
  assignment_id?: unknown;
  user_id?: unknown;
  company_id?: unknown;
};

async function revokeAccess(request: Request) {
  const adminCheck = await requireAdminContext(request);
  if (!adminCheck.ok) return adminCheck.response;
  const { adminUserId, supabase } = adminCheck.context;

  const parsed = await parseJsonObject(request);
  if (!parsed.ok) return parsed.response;
  const body = parsed.body as RevokeAccessRequest;

  if (
    body.assignment_id !== undefined &&
    body.assignment_id !== null &&
    typeof body.assignment_id !== "string"
  ) {
    return jsonError("assignment_id must be a valid UUID.", 400);
  }
  if (
    body.user_id !== undefined &&
    body.user_id !== null &&
    typeof body.user_id !== "string"
  ) {
    return jsonError("user_id must be a valid UUID.", 400);
  }
  if (
    body.company_id !== undefined &&
    body.company_id !== null &&
    typeof body.company_id !== "string"
  ) {
    return jsonError("company_id must be a valid UUID.", 400);
  }

  const assignmentId =
    typeof body.assignment_id === "string" ? body.assignment_id.trim() : "";
  const userId = typeof body.user_id === "string" ? body.user_id.trim() : "";
  const companyId =
    typeof body.company_id === "string" ? body.company_id.trim() : "";
  if (assignmentId) {
    if (!isValidUuid(assignmentId)) {
      return jsonError("assignment_id must be a valid UUID.", 400);
    }
  } else if (!userId || !isValidUuid(userId)) {
    return jsonError("Provide a valid assignment_id or user_id.", 400);
  }
  if (body.company_id !== undefined && body.company_id !== null && !companyId) {
    return jsonError("company_id must be a valid UUID.", 400);
  }
  if (companyId && !isValidUuid(companyId)) {
    return jsonError("company_id must be a valid UUID.", 400);
  }

  if (assignmentId) {
    const { error } = await supabase.rpc("revoke_employee_assignment", {
      p_assignment_id: assignmentId,
    });
    if (error) {
      return logAndJsonError(
        "revoke employee assignment",
        "Unable to revoke assignment.",
        500,
        error.message,
      );
    }
    await recordAdminAuditLog(supabase, {
      actorId: adminUserId,
      action: "admin_access_revoked",
      entityType: "company_assignment",
      entityId: assignmentId,
      details: {
        assignment_id: assignmentId,
        user_id: null,
        company_id: null,
      },
    });
    return Response.json({ success: true });
  }

  const { error: assignmentError } = await supabase.rpc(
    "revoke_employee_access",
    {
      p_employee_id: userId,
      p_company_id: companyId || null,
    },
  );
  if (assignmentError) {
    return logAndJsonError(
      "revoke employee access",
      "Unable to revoke company access.",
      500,
      assignmentError.message,
    );
  }

  await recordAdminAuditLog(supabase, {
    actorId: adminUserId,
    action: "admin_access_revoked",
    entityType: "user",
    entityId: userId,
    details: {
      assignment_id: null,
      user_id: userId,
      company_id: companyId || null,
    },
  });

  return Response.json({ success: true });
}

export async function POST(request: Request) {
  try {
    return await revokeAccess(request);
  } catch (error) {
    return logAndJsonError(
      "revokeAccess unhandled error",
      "Unable to revoke company access.",
      500,
      error,
    );
  }
}
