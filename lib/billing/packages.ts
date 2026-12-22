export type BillingPackage = {
  name: string;
  amount: number; // minor units (paise)
  currency: string;
  credits: number;
};

export const BILLING_PACKAGES: Record<string, BillingPackage> = {
  practice_1h: { name: "Practice session · 1 hour", amount: 25900, currency: "INR", credits: 1 },
  practice_2h: { name: "Practice bundle · 2 hours", amount: 50000, currency: "INR", credits: 2 },
  practice_10: { name: "Practice bundle · 10 sessions", amount: 250000, currency: "INR", credits: 10 },
};
