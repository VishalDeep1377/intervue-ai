import { AppShell } from "@/components/ui";
import { CopilotStudio } from "@/components/copilot-studio";

export default function CopilotPage() {
  return (
    <AppShell active="/copilot">
      <div>
        <p className="text-xs font-bold uppercase tracking-[.15em] text-caramel">
          Real-time companion
        </p>
        <h1 className="mt-2 text-3xl font-black">Live interview copilot</h1>
        <p className="mt-2 text-sm text-mocha">
          Permitted real-time audio capture and streaming transcription.
        </p>
        <div className="mt-6">
          <CopilotStudio />
        </div>
      </div>
    </AppShell>
  );
}
