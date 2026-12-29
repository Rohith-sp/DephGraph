import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { afterAuth } from "@/lib/after-auth";
import { authDisabled } from "@/lib/runtime";

const PUBLIC = ["/", "/login", "/register", "/forgot-password", "/auth/callback"];

export async function middleware(req: NextRequest) {
  // Opt-in, local only (throws on Vercel).
  if (authDisabled()) return NextResponse.next();

  const { pathname } = req.nextUrl;
  const isPublic = PUBLIC.some((p) => pathname === p);
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

  const toLogin = (error?: string) => {
    const dest = req.nextUrl.clone();
    dest.pathname = "/login";
    const back = afterAuth(pathname);
    dest.search = "";
    if (error) dest.searchParams.set("error", error);
    if (back !== "/overview" && back !== "/reset-password") dest.searchParams.set("next", back);
    return NextResponse.redirect(dest);
  };

  if (!url || !key) return isPublic ? NextResponse.next() : toLogin("unconfigured");

  let res = NextResponse.next({ request: req });
  const supabase = createServerClient(url, key, {
    cookies: {
      getAll: () => req.cookies.getAll(),
      setAll: (all) => {
        all.forEach(({ name, value }) => req.cookies.set(name, value));
        res = NextResponse.next({ request: req });
        all.forEach(({ name, value, options }) => res.cookies.set(name, value, options));
      },
    },
  });
  // Verifies the JWT locally against the project's cached JWKS; no round trip to Supabase per request.
  const { data } = await supabase.auth.getClaims();
  if (!data?.claims && !isPublic) return toLogin();
  // These pages are for visitors; keep any session cookie refreshed above. A failed attempt to connect GitHub
  // returns to /login with an error, which must stay readable.
  const visitorPage = pathname === "/" || ((pathname === "/login" || pathname === "/register") && !req.nextUrl.searchParams.has("error"));
  if (data?.claims && visitorPage) {
    const home = NextResponse.redirect(new URL("/overview", req.url));
    res.cookies.getAll().forEach((c) => home.cookies.set(c));
    return home;
  }
  return res;
}

export const config = {
  // Webhook is HMAC-authenticated in its own handler.
  matcher: ["/((?!_next/static|_next/image|favicon.ico|robots.txt|icon.svg|apple-icon.png|api/webhooks).*)"],
};
