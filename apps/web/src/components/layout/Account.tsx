import { signOut } from "@/app/actions";
import { Button } from "@/components/ui/button";
import { authDisabled } from "@/lib/api";
import { createClient } from "@/lib/supabase/server";

async function userLabel(): Promise<string> {
  if (authDisabled()) return "Dev mode (auth disabled)";
  const { data } = await (await createClient()).auth.getClaims();
  return data?.claims.email ?? "Signed out";
}

export async function Account() {
  const label = await userLabel();
  return (
    <div className="flex items-center gap-2 md:flex-col md:items-stretch">
      <span title={label} className="hidden truncate px-3 text-xs text-fg2 sm:block">
        {label}
      </span>
      {!authDisabled() && (
        <form action={signOut}>
          <Button variant="ghost" type="submit" className="w-full justify-start px-3 hover:bg-card/50">
            Sign out
          </Button>
        </form>
      )}
    </div>
  );
}
