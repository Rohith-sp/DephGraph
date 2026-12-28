import { NextResponse } from "next/server";
import { afterAuth } from "@/lib/after-auth";
import { clearGitHubToken, saveGitHubToken } from "@/lib/github-user";
import { createClient } from "@/lib/supabase/server";

// PKCE: GitHub sign-in, magic links, email confirmations and password resets land here with ?code=,
// which becomes a session cookie.
export async function GET(req: Request) {
  const { searchParams, origin } = new URL(req.url);
  const code = searchParams.get("code");
  if (code) {
    const { data, error } = await (await createClient()).auth.exchangeCodeForSession(code);
    if (!error) {
      // Supabase hands the GitHub token over only here; it is not kept across session refreshes.
      if (data.session?.provider_token) await saveGitHubToken(data.session.user.id, data.session.provider_token);
      else await clearGitHubToken();
      return NextResponse.redirect(`${origin}${afterAuth(searchParams.get("next"))}`);
    }
  }
  // An expired email link is "access_denied" too; only GitHub's text says that the user declined.
  const declined = searchParams.get("error") === "access_denied" && /denied/i.test(searchParams.get("error_description") ?? "");
  const why = declined ? "GitHub sign-in was cancelled" : "Sign-in link is invalid or expired";
  return NextResponse.redirect(`${origin}/login?error=${encodeURIComponent(why)}`);
}
