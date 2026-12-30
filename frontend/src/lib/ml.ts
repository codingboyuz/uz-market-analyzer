// ML grafiklari seriyalari (server va client komponentlar uchun umumiy)
export const SERIES = {
  model: { name: "Model (eng yaxshi 20%)", color: "var(--series-1)" },
  buyhold: { name: "Hammasini ushlab turish", color: "var(--series-2)" },
  momentum: { name: "Oxirgi o'zgarish takrorlanadi", color: "var(--series-3)" },
  random: { name: "Tasodifiy (median)", color: "var(--muted)" },
} as const;
