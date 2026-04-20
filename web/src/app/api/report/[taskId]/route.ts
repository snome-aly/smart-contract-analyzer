import { NextResponse } from "next/server";
import { readFile } from "fs/promises";
import path from "path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function sanitizeTaskId(value: string): string | null {
  return /^[a-zA-Z0-9_-]+$/.test(value) ? value : null;
}

export async function GET(
  request: Request,
  { params }: { params: Promise<{ taskId: string }> },
) {
  const { taskId } = await params;
  const safeTaskId = sanitizeTaskId(taskId);
  if (!safeTaskId) {
    return NextResponse.json({ error: "Invalid task id." }, { status: 400 });
  }

  const reportDir = path.resolve(process.env.REPORT_DIR || "./reports");
  const reportPath = path.resolve(reportDir, `${safeTaskId}.md`);
  if (!reportPath.startsWith(reportDir + path.sep) && reportPath !== reportDir) {
    return NextResponse.json({ error: "Invalid task id." }, { status: 400 });
  }

  // Optional ?filename= param lets the caller set a meaningful download name
  const url = new URL(request.url);
  const rawFilename = url.searchParams.get("filename");
  const filename = rawFilename
    ? rawFilename.replace(/[^a-zA-Z0-9._-]/g, "_").slice(0, 120) + ".md"
    : `${safeTaskId}.md`;

  try {
    const content = await readFile(reportPath, "utf-8");
    return new Response(content, {
      headers: {
        "Content-Type": "text/markdown; charset=utf-8",
        "Content-Disposition": `attachment; filename="${filename}"`,
      },
    });
  } catch {
    return NextResponse.json({ error: "Report not found." }, { status: 404 });
  }
}
