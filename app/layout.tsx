import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "Intervue AI — Practice with purpose",
  description: "Personalized interview preparation, realistic mock interviews and evidence-based coaching.",
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
