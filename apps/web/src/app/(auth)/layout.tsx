import Link from "next/link";
import { ProductShot } from "@/components/landing/ProductShot";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[5fr_6fr]">
      <main className="flex flex-col gap-10 p-6 sm:px-14 sm:py-8">
        <Link href="/" className="self-start text-xl font-semibold tracking-[-0.03em]">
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
