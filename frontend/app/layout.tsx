import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "CodeCelix Lead Finder",
    template: "%s | CodeCelix Lead Finder",
  },
  description: "Find businesses that publish WhatsApp but do not use chatbots.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
        <div
          aria-hidden="true"
          className="edge-shadow-left pointer-events-none fixed inset-y-0 left-0 z-20 hidden md:block md:w-8 lg:w-10 xl:w-12"
        />
        <div
          aria-hidden="true"
          className="edge-shadow-right pointer-events-none fixed inset-y-0 right-0 z-20 hidden md:block md:w-8 lg:w-10 xl:w-12"
        />
        {children}
      </body>
    </html>
  );
}
