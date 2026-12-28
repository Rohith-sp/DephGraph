import { GeistMono } from "geist/font/mono";
import type { Metadata } from "next";
import { Onest } from "next/font/google";
import { Toaster } from "sonner";
import "./globals.css";

const onest = Onest({ subsets: ["latin"], variable: "--font-onest" });

export const metadata: Metadata = {
  title: "DephGraph",
  description: "Find vulnerable packages you never installed yourself, see how they got in, and what to upgrade.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${onest.variable} ${GeistMono.variable}`}>
      <body className="min-h-screen">
        {children}
        <Toaster theme="light" />
      </body>
    </html>
  );
}
