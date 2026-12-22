import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import Providers from "./providers";
import Sidebar from "@/components/Sidebar";

const fira = localFont({
  variable: "--font-fira",
  src: [
    { path: "./fonts/FiraSans-Regular.woff2", weight: "400" },
    { path: "./fonts/FiraSans-Medium.woff2", weight: "500" },
    { path: "./fonts/FiraSans-Bold.woff2", weight: "700" },
    { path: "./fonts/FiraSans-Black.woff2", weight: "900" },
  ],
});

export const metadata: Metadata = {
  title: "Auto Video",
  description: "Từ xu hướng thành video ngắn, bạn chỉ cần duyệt",
};

// Runs before the first paint so the saved theme never flashes (see lib/theme.ts for the same logic).
const themeScript = `(function(){var m,c;try{m=localStorage.getItem("tav-mode");c=localStorage.getItem("tav-color")}catch(e){}
var d=document.documentElement;d.dataset.theme=m==="dark"||((!m||m==="system")&&matchMedia("(prefers-color-scheme: dark)").matches)?"dark":"light";d.dataset.color=c||"cam"})()`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" className={`${fira.variable} h-full antialiased`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body className="min-h-full bg-ground text-ink lg:flex">
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-surface focus:p-3">
          Tới nội dung chính
        </a>
        <Providers>
          <Sidebar />
          <main id="main" className="min-w-0 flex-1 px-4 py-6 sm:px-8 lg:py-8">
            {children}
          </main>
        </Providers>
      </body>
    </html>
  );
}
