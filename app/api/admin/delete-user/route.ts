import "server-only";

import {
  isValidUuid,
  jsonError,
  logAndJsonError,
  parseJsonObject,
  recordAdminAuditLog,
  requireAdminContext,
} from "@/lib/admin-api";

type DeleteUserRequest = {
  user_id?: unknown;
};

async function deleteUser(request: Request) {
  const adminCheck = await requireAdminContext(request);
  if (!adminCheck.ok) return adminCheck.response;
  const { adminUserId, supabase } = adminCheck.context;

  const parsed = await parseJsonObject(request);
  if (!parsed.ok) return parsed.response;
  const body = parsed.body as DeleteUserRequest;

  const userId = typeof body.user_id === "string" ? body.user_id.trim() : "";
  if (!isValidUuid(userId)) {
    return jsonError("user_id must be a valid UUID.", 400);
  }
  if (userId === adminUserId) {
    return jsonError("You cannot delete your own administrator account.", 400);
  }

  const { data: targetProfile } = await supabase
    .from("profiles")
    .select("email, role")
    .eq("id", userId)
    .returns<{ email: string; role: string }[]>()
    .maybeSingle();

  const { error: deleteError } = await supabase.auth.admin.deleteUser(userId);
  if (deleteError) {
    const isNotFound = deleteError.message.toLowerCase().includes("not found");
    return logAndJsonError(
      "delete user account",
      isNotFound
        ? "User account not found."
        : "Unable to delete user account.",
      isNotFound ? 404 : 500,
      deleteError.message,
    );
  }

  await recordAdminAuditLog(supabase, {
    actorId: adminUserId,
    action: "admin_user_deleted",
    entityType: "user",
    entityId: userId,
    details: {
      target_email: targetProfile?.email ?? null,
      target_role: targetProfile?.role ?? null,
    },
  });

  return Response.json({ success: true });
}

export async function POST(request: Request) {
  try {
    return await deleteUser(request);
  } catch (error) {
    return logAndJsonError(
      "deleteUser unhandled error",
      "Unable to delete user account.",
      500,
      error,
    );
  }
}

export async function DELETE(request: Request) {
  return POST(request);
}
