import "server-only";

import {
  isValidUuid,
  jsonError,
  logAndJsonError,
  parseJsonObject,
  recordAdminAuditLog,
  requireAdminContext,
} from "@/lib/admin-api";
import type { UserRole } from "@/types";

type CreateUserRequest = {
  email?: unknown;
  password?: unknown;
  full_name?: unknown;
  role?: unknown;
  company_id?: unknown;
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MAX_EMAIL_LENGTH = 254;
const MAX_FULL_NAME_LENGTH = 120;
const MIN_PASSWORD_LENGTH = 8;
const MAX_PASSWORD_LENGTH = 128;

async function cleanupFailedUserProvisioning(
  adminSupabase: Awaited<
    ReturnType<typeof requireAdminContext>
  > extends infer T
    ? T extends { ok: true; context: infer C }
      ? C extends { supabase: infer S }
        ? S
        : never
      : never
    : never,
  userId: string,
  deleteProfile: boolean,
) {
  if (deleteProfile) {
    const { error: cleanupProfileError } = await adminSupabase
      .from("profiles")
      .delete()
      .eq("id", userId);
    if (cleanupProfileError) {
      console.error(
        `[admin-api] Failed to clean up profile after provisioning error: ${cleanupProfileError.message}`,
      );
    }
  }
  const { error: cleanupUserError } =
    await adminSupabase.auth.admin.deleteUser(userId);
  if (cleanupUserError) {
    console.error(
      `[admin-api] Failed to clean up auth user after provisioning error: ${cleanupUserError.message}`,
    );
  }
}

async function createUser(request: Request) {
  const adminCheck = await requireAdminContext(request);
  if (!adminCheck.ok) return adminCheck.response;
  const { adminUserId, supabase: adminSupabase } = adminCheck.context;

  const parsed = await parseJsonObject(request);
  if (!parsed.ok) return parsed.response;
  const body = parsed.body as CreateUserRequest;

  const email =
    typeof body.email === "string" ? body.email.trim().toLowerCase() : "";
  const password = typeof body.password === "string" ? body.password : "";
  const fullName =
    typeof body.full_name === "string" ? body.full_name.trim() : "";
  const role = body.role;
  if (
    body.company_id !== undefined &&
    body.company_id !== null &&
    typeof body.company_id !== "string"
  ) {
    return jsonError("company_id must be a string.", 400);
  }
  const companyId =
    typeof body.company_id === "string" ? body.company_id.trim() : "";

  if (!email || email.length > MAX_EMAIL_LENGTH || !EMAIL_PATTERN.test(email)) {
    return jsonError("A valid email address is required.", 400);
  }
  if (
    password.length < MIN_PASSWORD_LENGTH ||
    password.length > MAX_PASSWORD_LENGTH
  ) {
    return jsonError(
      `Password must be between ${MIN_PASSWORD_LENGTH} and ${MAX_PASSWORD_LENGTH} characters long.`,
      400,
    );
  }
  if (!fullName || fullName.length > MAX_FULL_NAME_LENGTH) {
    return jsonError(
      `Full name is required and must be at most ${MAX_FULL_NAME_LENGTH} characters.`,
      400,
    );
  }
  if (role !== "admin" && role !== "employee" && role !== "company") {
    return jsonError("Role must be 'admin', 'employee', or 'company'.", 400);
  }
  if (companyId && !isValidUuid(companyId)) {
    return jsonError("company_id must be a valid UUID.", 400);
  }
  if (role === "company" && !companyId) {
    return jsonError(
      "A valid company_id is required for client company accounts.",
      400,
    );
  }
  if (role === "admin" && companyId) {
    return jsonError(
      "Administrator accounts cannot be linked to a specific company.",
      400,
    );
  }

  if (companyId) {
    const { data: company, error: companyError } = await adminSupabase
      .from("companies")
      .select("id")
      .eq("id", companyId)
      .returns<{ id: string }[]>()
      .maybeSingle();
    if (companyError) {
      return logAndJsonError(
        "validate company",
        "Unable to validate the selected company.",
        500,
        companyError.message,
      );
    }
    if (!company) {
      return jsonError("The selected company does not exist.", 400);
    }
  }

  const { data: createdUser, error: createError } =
    await adminSupabase.auth.admin.createUser({
      email,
      password,
      email_confirm: true,
    });

  if (createError) {
    const lowerMessage = createError.message.toLowerCase();
    const isDuplicate =
      lowerMessage.includes("already") || lowerMessage.includes("registered");
    return logAndJsonError(
      "create auth user",
      isDuplicate
        ? "An account with this email address already exists."
        : "Unable to create authentication user.",
      isDuplicate ? 409 : 400,
      createError.message,
    );
  }
  if (!createdUser.user) {
    return jsonError("Unable to create authentication user.", 500);
  }

  const userId = createdUser.user.id;
  const profile: {
    id: string;
    email: string;
    full_name: string;
    role: UserRole;
    company_id: string | null;
  } = {
    id: userId,
    email,
    full_name: fullName,
    role,
    company_id: role === "company" ? companyId : null,
  };
  const { error: profileWriteError } = await adminSupabase
    .from("profiles")
    .upsert(profile, { onConflict: "id" });

  if (profileWriteError) {
    await cleanupFailedUserProvisioning(adminSupabase, userId, false);
    return logAndJsonError(
      "upsert user profile",
      "Unable to create user profile.",
      500,
      profileWriteError.message,
    );
  }

  if (role === "employee" && companyId) {
    const { error: assignmentError } = await adminSupabase
      .from("company_employees")
      .insert({
        employee_id: userId,
        user_id: userId,
        company_id: companyId,
      });

    if (assignmentError) {
      await cleanupFailedUserProvisioning(adminSupabase, userId, true);
      return logAndJsonError(
        "assign employee to company",
        "Unable to assign employee to the selected company.",
        500,
        assignmentError.message,
      );
    }
  }

  await recordAdminAuditLog(adminSupabase, {
    actorId: adminUserId,
    action: "admin_user_created",
    entityType: "user",
    entityId: userId,
    details: {
      target_email: email,
      role,
      company_id: companyId || null,
    },
  });

  return Response.json({ success: true }, { status: 201 });
}

export async function POST(request: Request) {
  try {
    return await createUser(request);
  } catch (error) {
    return logAndJsonError(
      "createUser unhandled error",
      "Unable to complete user provisioning.",
      500,
      error,
    );
  }
}
