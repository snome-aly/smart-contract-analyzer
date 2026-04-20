import { NextResponse } from "next/server";

import { getAnalysisQueue, type AnalysisInputType, type AnalysisJobData } from "@/lib/queue";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RateLimitBucket = {
  count: number;
  resetAt: number;
};

declare global {
  var __scsaAnalyzeRateLimit: Map<string, RateLimitBucket> | undefined;
}

function isSupportedInputType(value: unknown): value is AnalysisInputType {
  return value === "onchain" || value === "git" || value === "local";
}

function isGitInputEnabled(): boolean {
  return process.env.ENABLE_GIT_INPUT === "true";
}

function isLocalInputEnabled(): boolean {
  return process.env.ENABLE_LOCAL_INPUT === "true";
}

function looksLikeAddress(value: string): boolean {
  return /^0x[a-fA-F0-9]{40}$/.test(value);
}

function looksLikeGitUrl(value: string): boolean {
  return /^https:\/\/github\.com\/[^/\s]+\/[^/\s]+(?:\.git)?$/.test(value);
}

function rateLimitMax(): number {
  return Number.parseInt(process.env.ANALYZE_RATE_LIMIT_MAX ?? "5", 10);
}

function rateLimitWindowMs(): number {
  return Number.parseInt(process.env.ANALYZE_RATE_LIMIT_WINDOW_MS ?? "600000", 10);
}

function clientIp(request: Request): string {
  const forwardedFor = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  return forwardedFor || request.headers.get("x-real-ip") || "unknown";
}

function consumeRateLimit(request: Request): { limited: false } | { limited: true; retryAfterSeconds: number } {
  const max = rateLimitMax();
  const windowMs = rateLimitWindowMs();
  if (!Number.isFinite(max) || !Number.isFinite(windowMs) || max <= 0 || windowMs <= 0) {
    return { limited: false };
  }

  const now = Date.now();
  const buckets = globalThis.__scsaAnalyzeRateLimit ?? new Map<string, RateLimitBucket>();
  globalThis.__scsaAnalyzeRateLimit = buckets;

  if (buckets.size > 10_000) {
    for (const [key, bucket] of buckets) {
      if (bucket.resetAt <= now) {
        buckets.delete(key);
      }
    }
  }

  const key = clientIp(request);
  const bucket = buckets.get(key);
  if (!bucket || bucket.resetAt <= now) {
    buckets.set(key, { count: 1, resetAt: now + windowMs });
    return { limited: false };
  }

  if (bucket.count >= max) {
    return { limited: true, retryAfterSeconds: Math.ceil((bucket.resetAt - now) / 1000) };
  }

  bucket.count += 1;
  return { limited: false };
}

export async function POST(request: Request) {
  let body: Partial<AnalysisJobData>;

  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Request body must be valid JSON." }, { status: 400 });
  }

  const inputType = body.inputType ?? "onchain";
  const inputValue = typeof body.inputValue === "string" ? body.inputValue.trim() : "";
  const network = typeof body.network === "string" && body.network.trim() ? body.network.trim() : "mainnet";
  const checkpoint = typeof body.checkpoint === "boolean" ? body.checkpoint : true;

  if (!isSupportedInputType(inputType)) {
    return NextResponse.json(
      { error: "inputType must be one of: onchain, git, local." },
      { status: 400 },
    );
  }

  if (inputType === "git" && !isGitInputEnabled()) {
    return NextResponse.json(
      { error: "Git repository analysis is disabled for this deployment." },
      { status: 403 },
    );
  }

  if (inputType === "local" && !isLocalInputEnabled()) {
    return NextResponse.json(
      { error: "Local path analysis is disabled for this deployment." },
      { status: 403 },
    );
  }

  if (!inputValue) {
    return NextResponse.json({ error: "inputValue is required." }, { status: 400 });
  }

  if (inputType === "onchain" && !looksLikeAddress(inputValue)) {
    return NextResponse.json(
      { error: "inputValue must be a valid 0x-prefixed contract address." },
      { status: 400 },
    );
  }

  if (inputType === "git" && !looksLikeGitUrl(inputValue)) {
    return NextResponse.json(
      { error: "inputValue must be a valid public GitHub repository URL." },
      { status: 400 },
    );
  }

  const quota = consumeRateLimit(request);
  if (quota.limited) {
    return NextResponse.json(
      { error: "Too many analysis requests. Please retry later." },
      {
        status: 429,
        headers: {
          "Retry-After": String(quota.retryAfterSeconds),
        },
      },
    );
  }

  const job = await getAnalysisQueue().add(
    "analyze",
    {
      inputType,
      inputValue,
      network,
      checkpoint,
    },
    {
      attempts: 2,
      backoff: {
        type: "exponential",
        delay: 5_000,
      },
      removeOnComplete: {
        age: 3_600,
        count: 100,
      },
      removeOnFail: {
        age: 86_400,
        count: 200,
      },
    },
  );

  const taskId = String(job.id);
  return NextResponse.json(
    {
      taskId,
      status: "queued",
      taskUrl: `/api/task/${taskId}`,
      streamUrl: `/api/stream/${taskId}`,
      reportUrl: `/api/report/${taskId}`,
    },
    { status: 202 },
  );
}
