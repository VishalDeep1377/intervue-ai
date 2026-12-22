import Link from "next/link";
import { AppShell } from "@/components/ui";
import { getWorkspaceSummary } from "@/lib/data/workspace";
import { ArrowUpRight, BookOpen, CalendarCheck, ChartNoAxesCombined, Clock3, Sparkles } from "lucide-react";

export const dynamic = "force-dynamic";

export default async function Dashboard() {
  const summary = await getWorkspaceSummary();
  const stats = [
    { label: "Practice sessions", value: String(summary.completedSessions), icon: BookOpen },
    { label: "Plan completion", value: `${summary.planCompletionPct}%`, icon: ChartNoAxesCombined },
    { label: "Minutes practiced", value: String(summary.totalMinutes), icon: Clock3 },
  ];

  return (
    <AppShell active="/dashboard">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-[.16em] text-caramel">
            Candidate workspace
          </p>
          <h1 className="mt-2 text-3xl font-black sm:text-4xl">Your next step starts here.</h1>
          <p className="mt-2 text-sm text-mocha">
            {summary.source === "supabase"
              ? "Connected to your saved preparation data."
              : "Demo mode: sample workspace preview without persistent history."}
          </p>
        </div>
        <Link
          href="/onboarding"
          className="rounded-full bg-espresso px-5 py-3 text-sm font-bold text-white"
        >
          Build my plan <ArrowUpRight className="ml-1 inline" size={15} />
        </Link>
      </div>

      <div className="mt-7 grid gap-3 sm:grid-cols-3">
        {stats.map((s) => (
          <div key={s.label} className="rounded-2xl border border-caramel/20 bg-white p-5">
            <s.icon className="text-caramel" />
            <p className="mt-4 text-3xl font-black">{s.value}</p>
            <p className="mt-1 text-xs text-mocha">{s.label}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-5 lg:grid-cols-[1.2fr_.8fr]">
        <section className="rounded-3xl bg-espresso p-7 text-ivory">
          <div className="flex items-center gap-2 text-sand">
            <Sparkles size={17} />
            <span className="text-xs font-bold uppercase tracking-[.15em]">
              Your preparation plan
            </span>
          </div>
          <h2 className="mt-4 text-2xl font-black">
            {summary.activePlanTitle ?? "Start with your target role."}
          </h2>
          <p className="mt-3 max-w-lg text-sm leading-6 text-ivory/70">
            {summary.activePlanTitle
              ? `Active plan progress is ${summary.planCompletionPct}%. Continue practicing to complete your roadmap.`
              : "Tell us what role you're preparing for. We'll create a starter roadmap and recommend your first practice activity."}
          </p>
          <Link
            href="/onboarding"
            className="mt-6 inline-flex rounded-full bg-sand px-5 py-3 text-sm font-bold text-espresso"
          >
            {summary.activePlanTitle ? "Update preparation plan" : "Set up my preparation plan"}{" "}
            <ArrowUpRight size={16} className="ml-2" />
          </Link>
        </section>

        <section className="rounded-3xl border border-caramel/20 bg-white p-6">
          <CalendarCheck className="text-caramel" />
          <h2 className="mt-4 text-xl font-black">A small step today</h2>
          <p className="mt-2 text-sm leading-6 text-mocha">
            Choose one question or open the Live Copilot to practice real-time question
            understanding.
          </p>
          <Link href="/copilot" className="mt-5 inline-flex items-center gap-2 text-sm font-bold">
            Open Live Copilot <ArrowUpRight size={15} />
          </Link>
        </section>
      </div>

      <section className="mt-6 rounded-3xl border border-caramel/20 bg-white p-6">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-black">Quick actions</h2>
          <span className="text-xs text-mocha">Workspace tools</span>
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-4">
          {[
            ["Open Live Copilot", "/copilot"],
            ["Practice a STAR answer", "/practice/star"],
            ["Start a mock interview", "/mock-interview"],
            ["Review your progress", "/progress"],
          ].map(([t, h]) => (
            <Link
              href={h}
              key={h}
              className="rounded-2xl bg-cream/70 p-4 text-sm font-bold hover:bg-cream"
            >
              {t} <ArrowUpRight size={15} className="inline" />
            </Link>
          ))}
        </div>
      </section>
    </AppShell>
  );
}
