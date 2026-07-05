import { WarRoomRunView } from "@/components/war-room/war-room-run-view";

interface PageProps {
  params: Promise<{ runId: string }>;
}

export default async function WarRoomRunPage({ params }: PageProps) {
  const { runId } = await params;

  return <WarRoomRunView runId={runId} />;
}
