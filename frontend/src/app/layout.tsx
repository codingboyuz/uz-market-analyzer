import type { Metadata } from "next";
import { Inter } from "next/font/google";
import Link from "next/link";
import { Nav } from "@/components/nav";
import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin", "cyrillic"] });

export const metadata: Metadata = {
  title: { default: "UZ Market Analyzer", template: "%s | UZ Market Analyzer" },
  description: "O'zbekiston fond bozori bo'yicha ma'lumot va ko'rsatkichlar (openinfo.uz asosida)",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="uz" className={`${inter.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">
        <header className="sticky top-0 z-20 border-b border-border bg-surface/90 backdrop-blur">
          <div className="mx-auto max-w-6xl px-4 py-3 flex flex-wrap items-center gap-x-6 gap-y-2">
            <Link href="/" className="font-semibold text-lg">
              UZ Market <span className="text-accent">Analyzer</span>
            </Link>
            <Nav />
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl px-4 py-6 flex-1">{children}</main>
        <footer className="border-t border-border bg-surface">
          <div className="mx-auto max-w-6xl px-4 py-5 text-xs text-muted leading-relaxed">
            <p>
              <strong>Ogohlantirish:</strong> Bu platforma faqat ma&apos;lumot va o&apos;rganish uchun.
              Investitsiya maslahati emas. Yangiliklar tahlili avtomatik (qoidalar va sun&apos;iy intellekt)
              tayyorlanadi va xato bo&apos;lishi mumkin — har doim asl manbani o&apos;qing. Bashorat, reyting va
              ML tajriba natijalari ham avtomatik hisoblanadi va kelajakni kafolatlamaydi. Aksiyalar narxi
              tushishi mumkin va siz pulingizning bir qismini yoki hammasini yo&apos;qotishingiz mumkin. Qaror
              qabul qilishdan oldin litsenziyalangan broker yoki maslahatchi bilan maslahatlashing.
            </p>
            <p className="mt-2">Ma&apos;lumotlar manbasi: openinfo.uz (Toshkent Respublika fond birjasi)</p>
          </div>
        </footer>
      </body>
    </html>
  );
}
