import { CreateRunForm } from "@/components/war-room/create-run-form";

export default function WarRoomPage() {
  return (
    <div className="max-w-xl">
      <h1 className="text-2xl font-semibold">War Room</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        Launch a multi-agent analysis and watch claims stream live.
      </p>
      <div className="mt-6">
        <CreateRunForm />
      </div>
    </div>
  );
}
