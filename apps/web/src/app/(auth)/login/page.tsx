import { AuthForm } from "@/components/layout/AuthForm";
import { afterAuth } from "@/lib/after-auth";

const ERRORS: Record<string, string> = {
  cancelled: "GitHub sign-in was cancelled",
  expired: "Sign-in link is invalid or expired",
  unconfigured: "Sign-in is not set up on this server. Tell your DephGraph admin.",
};

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { error, next } = await searchParams;
  return <AuthForm mode="login" initialError={typeof error === "string" && Object.hasOwn(ERRORS, error) ? ERRORS[error] : undefined} next={afterAuth(typeof next === "string" ? next : null)} />;
}
