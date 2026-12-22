import type { Metadata } from "next";
import "./globals.css";
import Providers from "./providers";
import Sidebar from "@/components/Sidebar";

export const metadata: Metadata = {
  title: "Auto Video",
  description: "Trend → kịch bản → video → đăng bài",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" className="h-full antialiased">
      <body className="flex min-h-full bg-zinc-50 text-zinc-900">
        <Providers>
          <Sidebar />
          <main className="min-w-0 flex-1 px-8 py-6">{children}</main>
        </Providers>
      </body>
    </html>
  );
}
