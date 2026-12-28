import Link from "next/link";
import { after } from "next/server";
import { MascotFace } from "@/components/mascot/MascotFace";
import { ProductShot } from "@/components/landing/ProductShot";
import { wakeApi } from "@/lib/api";

export const dynamic = "force-dynamic";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  after(wakeApi); // signing in takes a few seconds, about as long as an idle API needs to start
  return (
    <div className="grid min-h-screen lg:grid-cols-[5fr_6fr]">
      <main className="flex flex-col gap-10 p-6 sm:px-14 sm:py-8">
        <Link href="/" className="mascot-host flex items-center gap-2 self-start text-xl font-semibold tracking-[-0.03em]">
          <MascotFace size={36} />
          DephGraph
        </Link>
        <div className="flex flex-1 items-center">{children}</div>
      </main>
      <div aria-hidden className="hidden items-center bg-gradient-to-b from-[#cfe0ff] to-side p-10 lg:flex">
        <ProductShot />
      </div>
    </div>
  );
}
