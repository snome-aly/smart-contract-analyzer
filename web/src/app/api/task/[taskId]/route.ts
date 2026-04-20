import { NextResponse } from "next/server";

import { buildTaskSnapshot, getAnalysisQueue, getRedisConnection } from "@/lib/queue";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ taskId: string }> },
) {
  const { taskId } = await params;
  const job = await getAnalysisQueue().getJob(taskId);

  if (!job) {
    return NextResponse.json({ error: "Task not found." }, { status: 404 });
  }

  return NextResponse.json(await buildTaskSnapshot(job));
}

export async function DELETE(
  _request: Request,
  { params }: { params: Promise<{ taskId: string }> },
) {
  const { taskId } = await params;
  const queue = getAnalysisQueue();
  const redis = getRedisConnection();

  // Write cancel flag — worker polls this and clears the checkpoint on detection
  await redis.set(`scsa:cancel:${taskId}`, "1", "EX", 3600);

  // Only remove waiting/delayed jobs from the queue.
  // Do NOT remove active jobs — the Python worker is still running them and
  // will crash trying to mark a removed job as failed, which breaks the worker.
  // Active jobs are handled by the cancel flag alone.
  const job = await queue.getJob(taskId);
  if (job) {
    const state = await job.getState();
    if (state === "waiting" || state === "delayed") {
      try { await job.remove(); } catch {}
    }
  }

  return NextResponse.json({ ok: true });
}
