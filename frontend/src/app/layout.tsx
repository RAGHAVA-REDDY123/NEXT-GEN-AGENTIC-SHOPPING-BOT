import type { Metadata } from "next";
import { Plus_Jakarta_Sans, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-jakarta",
  weight: ["400", "500", "600", "700", "800"],
});

const mono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  title: "ShopPilot AI • Product & Policy Concierge",
  description: "AI Product & Store Policy Intelligence Concierge powered by LangGraph, Groq, and pgvector.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className={`${jakarta.variable} ${mono.variable} font-sans antialiased bg-[#0B0F19] text-gray-100 min-h-screen flex flex-col`}>
        {children}
      </body>
    </html>
  );
}
