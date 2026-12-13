import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import {
  isPathAllowedForRole,
  redirectPathForRole,
} from "@/lib/auth-redirect";
import type { UserRole } from "@/types";

function isUserRole(role: unknown): role is UserRole {
  return role === "admin" || role === "employee" || role === "company";
}

function redirectWithCookies(
  request: NextRequest,
  response: NextResponse,
  path: string,
  search = "",
) {
  const destination = request.nextUrl.clone();
  destination.pathname = path;
  destination.search = search;

  const redirectResponse = NextResponse.redirect(destination);
  for (const cookie of response.cookies.getAll()) {
    redirectResponse.cookies.set(cookie);
  }
  return redirectResponse;
}

export async function proxy(request: NextRequest) {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const supabaseKey =
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ??
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

  if (!supabaseUrl || !supabaseKey) {
    return redirectWithCookies(request, NextResponse.next(), "/login");
  }

  let response = NextResponse.next({ request });
  const supabase = createServerClient(supabaseUrl, supabaseKey, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        for (const { name, value } of cookiesToSet) {
          request.cookies.set(name, value);
        }
        response = NextResponse.next({ request });
        for (const cookie of cookiesToSet) {
          response.cookies.set(cookie.name, cookie.value, cookie.options);
        }
      },
    },
  });

  try {
    const { data: userData, error: userError } = await supabase.auth.getUser();
    if (userError || !userData.user) {
      return redirectWithCookies(request, response, "/login");
    }

    const { data: profile, error: profileError } = await supabase
      .from("profiles")
      .select("role")
      .eq("id", userData.user.id)
      .maybeSingle();

    const role = profile?.role;
    if (profileError || !isUserRole(role)) {
      return redirectWithCookies(request, response, "/login");
    }

    if (!isPathAllowedForRole(request.nextUrl.pathname, role)) {
      return redirectWithCookies(
        request,
        response,
        redirectPathForRole(role),
      );
    }
    return response;
  } catch {
    const acceptsJson =
      request.headers.get("accept")?.toLowerCase().includes("application/json") ??
      false;
    if (acceptsJson) {
      return NextResponse.json(
        { error: "Access verification is temporarily unavailable. Please try again." },
        { status: 503 },
      );
    }
    return redirectWithCookies(
      request,
      response,
      "/login",
      "?error=auth_unavailable",
    );
  }
}

export const config = {
  matcher: ["/admin/:path*", "/employee/:path*", "/dashboard/:path*"],
};
