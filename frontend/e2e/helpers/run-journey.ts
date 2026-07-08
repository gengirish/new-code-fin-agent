import type { Page } from "@playwright/test";

import { RunDetailPage } from "../pages/run-detail.page";
import { WarRoomPage } from "../pages/war-room.page";

/** Start a stub analysis run and wait until the worker marks it completed. */
export async function completeStubRun(
  page: Page,
  ticker: string,
  timeoutMs = 120_000,
): Promise<{ warRoom: WarRoomPage; runDetail: RunDetailPage }> {
  const warRoom = new WarRoomPage(page);
  const runDetail = new RunDetailPage(page);

  await warRoom.goto();
  await warRoom.startRun(ticker);
  await runDetail.waitForCompleted(timeoutMs);

  return { warRoom, runDetail };
}
