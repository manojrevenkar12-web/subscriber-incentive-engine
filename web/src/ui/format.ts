export const eur = (x: number) => `${x < 0 ? "−" : ""}€${Math.abs(Math.round(x)).toLocaleString("en-GB")}`;
export const signedEur = (x: number) => `${x < 0 ? "−" : "+"}€${Math.abs(Math.round(x)).toLocaleString("en-GB")}`;
export const pct = (x: number) => `${Math.round(100 * x)}%`;
export const cents = (x: number) => `${x < 0 ? "−" : "+"}€${Math.abs(x).toFixed(2)}`;

export const ACTIONS: { id: string; label: string; color: string }[] = [
  { id: "disc15x3", label: "15% off, 3 boxes", color: "var(--a-disc15)" },
  { id: "pause", label: "Pause 2 weeks", color: "var(--a-pause)" },
  { id: "winback_optin", label: "Win-back, opt-in", color: "var(--a-optin)" },
  { id: "disc30x2", label: "30% off, 2 boxes", color: "var(--a-disc30)" },
  { id: "winback_silent", label: "Win-back, silent reactivation", color: "var(--loss)" },
];
export const ACTION_LABEL: Record<string, string> = Object.fromEntries([["none", "No offer"], ...ACTIONS.map((a) => [a.id, a.label])]);
