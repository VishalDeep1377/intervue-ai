import Link from "next/link";
import { AppShell } from "@/components/ui";
import { getWorkspaceSummary } from "@/lib/data/workspace";
import { ArrowUpRight, ChartNoAxesCombined, Target, TrendingUp } from "lucide-react";

export const dynamic = "force-dynamic";

export default async function Progress() {
  const summary = await getWorkspaceSummary();

  return (
    <AppShell active="/progress">
      <p className="text-xs font-bold uppercase tracking-[.15em] text-caramel">Your development</p>
      <h1 className="mt-2 text-3xl font-black">Progress &amp; reflection</h1>
      <p className="mt-2 text-sm text-mocha">
        Progress tracking reflects only your saved practice sessions and feedback reports.
      </p>

      <div className="mt-6 grid gap-4 md:grid-cols-3">
        {[
          {
            i: Target,
            t: "Completed sessions",
            v: `${summary.completedSessions} recorded`,
          },
          {
            i: ChartNoAxesCombined,
            t: "Feedback reports",
            v: `${summary.feedbackCount} saved`,
          },
          {
            i: TrendingUp,
            t: "Plan progress",
            v: summary.activePlanTitle ? `${summary.planCompletionPct}% completed` : "No active plan yet",
          },
        ].map((x) => (
          <div key={x.t} className="rounded-2xl border border-caramel/20 bg-white p-5">
            <x.i className="text-caramel" />
            <h2 className="mt-4 font-bold">{x.t}</h2>
            <p className="mt-2 text-sm text-mocha">{x.v}</p>
          </div>
        ))}
      </div>

      <section className="mt-6 rounded-3xl border border-caramel/20 bg-white p-6">
        <h2 className="text-lg font-black">Recent practice history</h2>
        {summary.recentSessions.length === 0 ? (
          <div className="mt-4 rounded-2xl bg-cream/60 p-5 text-sm text-mocha">
            <p>
              No saved practice sessions yet. Complete a STAR practice session or set up a
              preparation plan to see real progress here.
            </p>
            <Link
              href="/practice/star"
              className="mt-3 inline-flex items-center gap-1 font-bold text-espresso underline"
            >
              Start STAR practice <ArrowUpRight size={14} />
            </Link>
          </div>
        ) : (
          <div className="mt-4 space-y-2">
            {summary.recentSessions.map((s) => (
              <div
                key={s.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-ivory px-4 py-3 text-sm"
              >
                <div>
                  <p className="font-bold capitalize text-espresso">
                    {s.sessionType.replace(/_/g, " ")}
                  </p>
                  <p className="text-xs text-mocha">
                    {new Date(s.createdAt).toLocaleDateString()} · {s.durationMinutes} min
                  </p>
                </div>
                <span className="rounded-full bg-cream px-3 py-1 text-xs font-bold capitalize text-mocha">
                  {s.status}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </AppShell>
  );
}
