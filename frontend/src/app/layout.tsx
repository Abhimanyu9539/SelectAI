import type { Metadata } from "next";
import { Geist_Mono, Inter, Space_Grotesk } from "next/font/google";
import { Suspense } from "react";

import { TopBar } from "@/components/TopBar";

import { Providers } from "./providers";
import "./globals.css";

const inter = Inter({ variable: "--font-sans", subsets: ["latin"] });
const spaceGrotesk = Space_Grotesk({ variable: "--font-display", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Select AI",
  description: "Ask your plant and quality data in plain English.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${spaceGrotesk.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col">
        <Providers>
          {/* The top bar hides itself on /login. It reads the path, which routes like /c/[id] only know
              per request, so their prerendered shell shows an empty bar until it streams in. */}
          <Suspense fallback={<div className="h-16 bg-slate-900" />}>
            <TopBar />
          </Suspense>
          {children}
        </Providers>
      </body>
    </html>
  );
}
