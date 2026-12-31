import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CREOVA – Your Autonomous AI Social Media Manager",
  description: "Create Once. Grow Everywhere. Automate Your Digital Presence.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased bg-slate-50 text-slate-900">
        {children}
      </body>
    </html>
  );
}
