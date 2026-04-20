import { Job, Queue, QueueEvents } from "bullmq";
import IORedis from "ioredis";

export const QUEUE_NAME = "contract-analysis";

export type AnalysisInputType = "onchain" | "git" | "local";

export interface AnalysisJobData {
  inputType: AnalysisInputType;
  inputValue: string;
  network?: string;
  checkpoint?: boolean;
}

export interface AnalysisProgress {
  status: string;
  progress: number;
  currentStep: string;
  currentNode?: string;
  updatedAt?: string;
  reportUrl?: string;
}

export interface AnalysisJobResult {
  reportUrl: string;
  reportPath: string;
  summaryPath: string;
  tracePath: string;
  summary: Record<string, unknown>;
}

export interface AnalysisTaskSnapshot extends AnalysisProgress {
  taskId: string;
  state: string;
  result?: AnalysisJobResult;
  error?: string;
}

declare global {
  var __scsaRedisConnection: IORedis | undefined;
  var __scsaAnalysisQueue:
    | Queue<AnalysisJobData, AnalysisJobResult, "analyze">
    | undefined;
}

function redisUrl(): string {
  return process.env.REDIS_URL ?? "redis://localhost:6379";
}

function createRedisConnection(): IORedis {
  return new IORedis(redisUrl(), {
    maxRetriesPerRequest: null,
  });
}

export function getRedisConnection(): IORedis {
  if (!globalThis.__scsaRedisConnection) {
    globalThis.__scsaRedisConnection = createRedisConnection();
  }
  return globalThis.__scsaRedisConnection;
}

export function getAnalysisQueue(): Queue<AnalysisJobData, AnalysisJobResult, "analyze"> {
  if (!globalThis.__scsaAnalysisQueue) {
    globalThis.__scsaAnalysisQueue = new Queue<AnalysisJobData, AnalysisJobResult, "analyze">(QUEUE_NAME, {
      connection: getRedisConnection(),
    });
  }

  return globalThis.__scsaAnalysisQueue;
}

export function createQueueEvents(): QueueEvents {
  // QueueEvents uses a dedicated blocking connection; do not share the producer client.
  return new QueueEvents(QUEUE_NAME, { connection: createRedisConnection() });
}

function isProgressShape(value: unknown): value is AnalysisProgress {
  if (!value || typeof value !== "object") {
    return false;
  }

  const candidate = value as Partial<AnalysisProgress>;
  return (
    typeof candidate.status === "string" &&
    typeof candidate.progress === "number" &&
    typeof candidate.currentStep === "string"
  );
}

export function normalizeProgress(
  progress: Job<AnalysisJobData, AnalysisJobResult, "analyze">["progress"],
  state: string,
  result?: AnalysisJobResult,
): AnalysisProgress {
  if (isProgressShape(progress)) {
    return {
      ...progress,
      reportUrl: progress.reportUrl ?? result?.reportUrl,
    };
  }

  if (state === "completed") {
    return {
      status: "completed",
      progress: 100,
      currentStep: "Analysis complete",
      reportUrl: result?.reportUrl,
    };
  }

  if (state === "failed") {
    return {
      status: "failed",
      progress: 100,
      currentStep: "Analysis failed",
    };
  }

  return {
    status: state,
    progress: typeof progress === "number" ? progress : 0,
    currentStep: "",
  };
}

export async function buildTaskSnapshot(
  job: Job<AnalysisJobData, AnalysisJobResult, "analyze">,
): Promise<AnalysisTaskSnapshot> {
  const state = await job.getState();
  const result = state === "completed" ? (job.returnvalue as AnalysisJobResult) : undefined;
  const progress = normalizeProgress(job.progress, state, result);

  return {
    taskId: String(job.id),
    state,
    ...progress,
    result,
    error: state === "failed" ? job.failedReason : undefined,
  };
}
