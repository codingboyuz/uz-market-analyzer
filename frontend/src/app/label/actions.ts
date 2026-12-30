"use server";

import { refresh } from "next/cache";
import { apiPost } from "@/lib/api";

export async function saveLabel(formData: FormData) {
  const id = Number(formData.get("id"));
  const verdict = String(formData.get("verdict") ?? "save");
  const body: Record<string, unknown> = {};
  if (verdict === "correct") {
    body.analysis_correct = true;
  } else {
    const rel = formData.get("relevant");
    body.relevant = rel === "1";
    body.category = rel === "1" ? String(formData.get("category")) : "boshqa";
    body.impact = String(formData.get("impact"));
    body.importance = Number(formData.get("importance"));
    body.analysis_correct = false;
  }
  if (!Number.isInteger(id) || id <= 0) return;
  await apiPost(`/api/news/${id}/label`, body);
  refresh();
}
