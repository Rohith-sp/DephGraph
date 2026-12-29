"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { GitHubButton } from "@/components/layout/GitHubButton";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { createClient } from "@/lib/supabase/client";

type Mode = "login" | "register" | "forgot" | "reset";
const TITLE = { login: "Sign in", register: "Create account", forgot: "Reset your password", reset: "Choose a new password" };
const SUBMIT = { login: "Sign in", register: "Sign up", forgot: "Email me a reset link", reset: "Save password" };
const BACK = {
  login: { href: "/", label: "Back to home" },
  register: { href: "/", label: "Back to home" },
  forgot: { href: "/login", label: "Back to sign in" },
  reset: { href: "/overview", label: "Back to overview" },
};
const link = "font-medium text-fg underline underline-offset-4 hover:text-accent";

export function AuthForm({ mode, initialError, next = "/overview" }: { mode: Mode; initialError?: string; next?: string }) {
  const router = useRouter();
  const [error, setError] = useState(initialError ?? "");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const entry = mode === "login" || mode === "register";

  async function go(formEl: HTMLFormElement, magic: boolean) {
    const form = new FormData(formEl);
    const email = String(form.get("email") ?? "");
    const password = String(form.get("password") ?? "");
    setError("");
    setInfo("");
    if (!process.env.NEXT_PUBLIC_SUPABASE_URL || !process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY) {
      return setError("Sign-in is not set up on this server. Tell your DephGraph admin.");
    }
    setBusy(true);
    const auth = createClient().auth;
    const redirectTo = `${window.location.origin}/auth/callback`;
    const submit = async () => {
      if (magic) return auth.signInWithOtp({ email, options: { emailRedirectTo: `${redirectTo}?next=${next}` } });
      if (mode === "login") return auth.signInWithPassword({ email, password });
      if (mode === "register") return auth.signUp({ email, password, options: { emailRedirectTo: redirectTo } });
      if (mode === "forgot") return auth.resetPasswordForEmail(email, { redirectTo: `${redirectTo}?next=/reset-password` });
      return auth.updateUser({ password });
    };
    const { data, error: err } = await submit();
    setBusy(false);
    if (err) return setError(err.message);
    if (mode === "forgot") return setInfo("If that address has an account, a reset link is on its way.");
    // Without email confirmation, sign-up already returns a session.
    if (magic || (mode === "register" && !(data && "session" in data && data.session))) {
      return setInfo("Check your email to continue.");
    }
    router.replace(next);
    router.refresh();
  }

  return (
    <div className="w-full max-w-sm space-y-5">
      <Link href={BACK[mode].href} className="-ml-1 inline-flex min-h-11 items-center gap-2 px-1 text-fg2 underline-offset-4 hover:text-fg hover:underline">
        <span aria-hidden>←</span> {BACK[mode].label}
      </Link>
      <h1>{TITLE[mode]}</h1>
      {entry && (
        <>
          <GitHubButton next={next} className="w-full">
            Continue with GitHub
          </GitHubButton>
          <div className="flex items-center gap-3 text-xs text-fg2 before:h-px before:flex-1 before:bg-line after:h-px after:flex-1 after:bg-line">
            or use email
          </div>
        </>
      )}
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void go(e.currentTarget, false);
        }}
      >
        {mode !== "reset" && (
          <label className="flex flex-col gap-1.5 text-fg2">
            Email
            <Input name="email" type="email" required autoComplete="email" />
          </label>
        )}
        {mode !== "forgot" && (
          <label className="flex flex-col gap-1.5 text-fg2">
            Password
            <Input
              name="password"
              type="password"
              minLength={8}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              required
            />
          </label>
        )}
        {error && (
          <p role="alert" className="text-crit">
            {error}
          </p>
        )}
        {info && (
          <p role="status" className="text-fg2">
            {info}
          </p>
        )}
        <Button type="submit" variant={entry ? "outline" : "default"} className="w-full" disabled={busy}>
          {SUBMIT[mode]}
        </Button>
        {mode === "login" && (
          <div className="flex justify-between gap-4 [&>*]:inline-flex [&>*]:min-h-10 [&>*]:items-center">
            <button
              type="button"
              className={link}
              disabled={busy}
              onClick={(e) => {
                const f = e.currentTarget.form;
                const email = f?.elements.namedItem("email") as HTMLInputElement | null;
                if (f && email?.reportValidity()) void go(f, true);
              }}
            >
              Email me a link
            </button>
            <Link href="/forgot-password" className={link}>
              Forgot password?
            </Link>
          </div>
        )}
      </form>
      {mode !== "reset" && (
        <p className="text-fg2">
          {mode === "login" ? "New here? " : "Have an account? "}
          <Link href={mode === "login" ? "/register" : "/login"} className={link}>
            {mode === "login" ? "Create an account" : "Sign in"}
          </Link>
        </p>
      )}
    </div>
  );
}
