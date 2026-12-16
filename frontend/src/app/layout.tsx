import type { Metadata } from "next";
import { Manrope, DM_Sans } from "next/font/google";
import "./globals.css";
import { DashboardShell } from "@/components/DashboardShell";

const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin"],
  weight: ["500", "600"],
});

const dmSans = DM_Sans({
  variable: "--font-dm-sans",
  subsets: ["latin"],
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  title: "DAASTER — Cinematic Video Discovery & Production",
  description:
    "Local AI-powered Joseph Vijay video discovery, clipping, and editing workstation.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${manrope.variable} ${dmSans.variable} h-full antialiased dark`}
    >
      <body className="min-h-full bg-[#111111] text-white">
        <DashboardShell>{children}</DashboardShell>
      </body>
    </html>
  );
}
