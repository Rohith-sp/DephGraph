import Link from "next/link";
import { signOut } from "@/app/actions";
import { Button, buttonVariants } from "@/components/ui/button";
import { authDisabled, inDemo } from "@/lib/api";
import { createClient } from "@/lib/supabase/server";

async function userLabel(): Promise<string> {
  if (authDisabled()) return "Dev mode (auth disabled)";
  const { data } = await (await createClient()).auth.getClaims();
  return data?.claims.email ?? "Signed out";
}

export async function Account() {
  if (await inDemo())
    return (
      <Link href="/login" className={buttonVariants({ size: "sm" })}>
        Sign in
      </Link>
    );
  const label = await userLabel();
  return (
    <div className="flex items-center gap-1">
      <span title={label} className="hidden max-w-[13em] truncate text-xs text-fg2 sm:block lg:max-w-[9em] xl:max-w-[14em]">
        {label}
      </span>
      {!authDisabled() && (
        <form action={signOut}>
          <Button variant="ghost" type="submit" className="whitespace-nowrap px-3 hover:bg-card/50">
            Sign out
          </Button>
        </form>
      )}
    </div>
  );
}
