import type { Metadata } from "next";
import "./globals.css";
import { LanguageProvider } from "@/components/LanguageContext";
import { Navbar } from "@/components/Navbar";

export const metadata: Metadata = {
  title: "Pong-Sensei — Table Tennis Match Review & AI Coach",
  description:
    "Auto-cut dead time, 60-second rapid rally tagging, and evidence-backed AI tactical reports.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh">
      <body className="min-h-screen antialiased">
        <LanguageProvider>
          <Navbar />
          <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">{children}</main>
        </LanguageProvider>
      </body>
    </html>
  );
}
