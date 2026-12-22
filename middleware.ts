import { createServerClient, type CookieOptions } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
export async function middleware(request: NextRequest) {
 const protectedPaths = ["/dashboard", "/copilot", "/onboarding", "/practice", "/mock-interview", "/questions", "/progress", "/billing", "/admin"];
 const isProtected = protectedPaths.some((p) => request.nextUrl.pathname.startsWith(p));
 if (!isProtected || process.env.NEXT_PUBLIC_DEMO_MODE === "true") return NextResponse.next();
 const url = process.env.NEXT_PUBLIC_SUPABASE_URL; const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
 if (!url || !key) return NextResponse.redirect(new URL("/login?setup=required", request.url));
 let response = NextResponse.next({ request });
 const supabase = createServerClient(url, key, { cookies: {
  getAll: () => request.cookies.getAll(),
  setAll(cookiesToSet: { name: string; value: string; options: CookieOptions }[]) { cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value)); response = NextResponse.next({ request }); cookiesToSet.forEach(({ name, value, options }) => response.cookies.set(name, value, options)); }
 }});
 const { data: { user } } = await supabase.auth.getUser();
 if (!user) return NextResponse.redirect(new URL("/login", request.url));
 if (request.nextUrl.pathname.startsWith("/admin")) {
  const allowed = (process.env.ADMIN_USER_IDS || "").split(",").map(s => s.trim()).filter(Boolean);
  if (!allowed.includes(user.id)) return NextResponse.redirect(new URL("/dashboard?denied=1", request.url));
 }
 return response;
}
export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };
