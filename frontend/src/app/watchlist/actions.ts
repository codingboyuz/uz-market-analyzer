"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { ApiError, apiPost } from "@/lib/api";

// Faqat ichki sahifalarga qaytamiz (ochiq redirect bo'lmasin)
function safeBack(v: FormDataEntryValue | null): string {
  const s = typeof v === "string" ? v : "";
  return s.startsWith("/") && !s.startsWith("//") ? s : "/watchlist";
}

export async function changeWatch(formData: FormData) {
  const key = String(formData.get("key") ?? "").trim();
  const op = formData.get("op") === "remove" ? "remove" : "add";
  const back = safeBack(formData.get("back"));
  let error: string | null = null;
  if (!key) {
    error = "Ticker yoki ISIN yozing (masalan HMKB).";
  } else {
    try {
      await apiPost(op === "add" ? "/api/watchlist" : "/api/watchlist/remove", { key: key.slice(0, 16) });
    } catch (e) {
      error = e instanceof ApiError && e.status !== 0 ? e.message : "Backend javob bermadi.";
    }
  }
  if (error) {
    const sep = back.includes("?") ? "&" : "?";
    redirect(`${back}${sep}err=${encodeURIComponent(error)}`);
  }
  refresh();
}
