import { NextResponse } from "next/server";

export const runtime = "nodejs";

export async function GET() {
  return NextResponse.json({
    ok: true,
    service: "next",
    redisUrlConfigured: Boolean(process.env.REDIS_URL),
    reportDir: process.env.REPORT_DIR ?? "/app/reports"
  });
}
