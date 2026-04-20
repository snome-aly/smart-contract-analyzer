import { NextResponse } from "next/server";

import { buildTaskSnapshot, getAnalysisQueue } from "@/lib/queue";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/**
 * GET /api/tasks/active
 * Returns the most recent active/waiting job, if any.
 * Used on page load to auto-restore a running task when localStorage has no entry.
 */
export async function GET() {
  const queue = getAnalysisQueue();

  // Check active first, then waiting
  const [active, waiting] = await Promise.all([
    queue.getJobs(["active"]),
    queue.getJobs(["waiting", "delayed"]),
  ]);

  const candidates = [...active, ...waiting];
  if (candidates.length === 0) {
    return NextResponse.json({ task: null });
  }

  // Most recently added job (highest numeric id)
  const latest = candidates.sort((a, b) => Number(b.id) - Number(a.id))[0];
  const snapshot = await buildTaskSnapshot(latest);

  return NextResponse.json({
    task: {
      taskId: String(latest.id),
      taskUrl: `/api/task/${latest.id}`,
      streamUrl: `/api/stream/${latest.id}`,
      reportUrl: `/api/report/${latest.id}`,
      inputType: latest.data.inputType,
      inputValue: latest.data.inputValue,
    },
    snapshot,
  });
}
