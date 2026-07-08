import { CreateRunForm } from "@/components/war-room/create-run-form";
import { PreviousRunsList } from "@/components/war-room/previous-runs-list";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";

export default function WarRoomPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Live analysis"
        title="War Room"
        description="Launch a multi-agent run and watch analysts post claims, debate, and reach a portfolio decision — streamed in real time."
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_300px] animate-in animate-in-delay-1">
        <CreateRunForm />

        <Panel className="h-fit">
          <h2 className="font-display text-base font-medium">What you&apos;ll see</h2>
          <ul className="mt-4 space-y-3 text-sm text-muted-foreground">
            <li className="flex gap-2">
              <span className="text-accent">→</span>
              Analyst steps as fundamentals, sentiment, news, and technical complete
            </li>
            <li className="flex gap-2">
              <span className="text-bull">→</span>
              Bull vs bear debate rounds with logged transcripts
            </li>
            <li className="flex gap-2">
              <span className="text-bear">→</span>
              Risk committee pushback before PM final conviction
            </li>
          </ul>
        </Panel>
      </div>

      <PreviousRunsList />
    </div>
  );
}
