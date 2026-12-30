"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

const NAV = [
  { href: "/", label: "Bosh sahifa" },
  { href: "/learn", label: "Yangi boshlovchilar" },
  { href: "/stocks", label: "Aksiyalar" },
  { href: "/signals", label: "Qachon olish / sotish" },
  { href: "/recommendations", label: "Nimaga e'tibor berish" },
  { href: "/watchlist", label: "Kuzatuvim" },
  { href: "/news", label: "Yangiliklar" },
];

// Tajribali foydalanuvchilar uchun: menyuda yashirin
const MORE = [
  { href: "/strategies", label: "Strategiyalar sinovi" },
  { href: "/rating", label: "Reyting va bashorat" },
  { href: "/experiment", label: "ML tajriba" },
  { href: "/status", label: "Ma'lumot holati" },
  { href: "/label", label: "Yangiliklarni belgilash" },
];

// usePathname() faqat so'rov paytida ma'lum: prerender'da faol bo'lim belgisiz menyu chiqadi
export function Nav() {
  return (
    <Suspense fallback={<NavLinks path={null} />}>
      <ActiveNav />
    </Suspense>
  );
}

function ActiveNav() {
  return <NavLinks path={usePathname()} />;
}

function isActive(path: string | null, href: string) {
  return path !== null && (href === "/" ? path === "/" : path.startsWith(href));
}

const linkCls = (active: boolean) => `px-3 py-1.5 rounded-md transition-colors ${active
  ? "bg-accent-soft text-fg font-medium"
  : "text-muted hover:text-fg hover:bg-accent-soft"}`;

function NavLinks({ path }: { path: string | null }) {
  const moreActive = MORE.some((n) => isActive(path, n.href));
  return (
    <nav className="flex flex-wrap items-center gap-1 text-sm" aria-label="Asosiy menyu">
      {NAV.map((n) => {
        const active = isActive(path, n.href);
        return (
          <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined} className={linkCls(active)}>
            {n.label}
          </Link>
        );
      })}
      <details className="relative">
        <summary className={`list-none cursor-pointer ${linkCls(moreActive)}`}>Ko&apos;proq ▾</summary>
        <div className="absolute right-0 mt-1 w-56 card p-1 shadow-lg z-30 flex flex-col">
          <span className="px-3 py-1 text-[11px] text-muted">Tajribali foydalanuvchilar uchun</span>
          {MORE.map((n) => {
            const active = isActive(path, n.href);
            return (
              <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined} className={linkCls(active)}>
                {n.label}
              </Link>
            );
          })}
        </div>
      </details>
    </nav>
  );
}
