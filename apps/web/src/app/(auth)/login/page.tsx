import { AuthForm } from "@/components/layout/AuthForm";
import { afterAuth } from "@/lib/after-auth";

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { error, next } = await searchParams;
  return <AuthForm mode="login" initialError={typeof error === "string" ? error : undefined} next={afterAuth(typeof next === "string" ? next : null)} />;
}
