import "./base.css";
import "./globals.css";
import Script from "next/script";
import type { ReactNode } from "react";
import { ToastProvider } from "@/components/Toast";

export const metadata = { title: "TaxMate HKD", description: "Sổ sách và kê khai thuế cho hộ kinh doanh" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700&family=Geist+Mono:wght@400;500&display=swap" />
        <Script src="https://unpkg.com/@phosphor-icons/web@2.1.1" strategy="beforeInteractive" />
        <Script id="theme" strategy="beforeInteractive">{`try{var s=localStorage.getItem("theme");if(s==="dark"||(!s&&matchMedia("(prefers-color-scheme: dark)").matches))document.documentElement.dataset.theme="dark"}catch(e){}`}</Script>
      </head>
      <body><ToastProvider>{children}</ToastProvider></body>
    </html>
  );
}
