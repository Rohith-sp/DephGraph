import Link from "next/link";
import { Mascot } from "@/components/mascot/Mascot";
import { buttonVariants } from "@/components/ui/button";

// Addresses that match no page. A missing record inside the dashboard has its own page with the navbar.
export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col items-center justify-center gap-4 p-6 text-center">
      <Mascot mood="lost" size={128} />
      <h1>Page not found</h1>
      <p className="text-fg2">Nothing lives at this address.</p>
      <Link href="/" className={buttonVariants()}>
        Back to home
      </Link>
    </main>
  );
}
