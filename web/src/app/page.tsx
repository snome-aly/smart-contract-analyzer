"use client";

import { useEffect, useState } from "react";

import AnalyzeForm, { type SubmittedTask } from "./components/AnalyzeForm";
import HistoryList, { type HistoryEntry, loadHistory, pushHistory } from "./components/HistoryList";
import ProgressPanel, { type TaskSnapshot } from "./components/ProgressPanel";
import ReportViewer from "./components/ReportViewer";

const capabilities = [
  { text: "Detects reentrancy, integer overflow, access control flaws, and 90+ vulnerability patterns" },
  { text: "Three analysis engines run in parallel — static analysis, symbolic execution, and lint checks" },
  { text: "AI layer synthesizes findings into prioritized, human-readable security recommendations" },
];

const GIT_INPUT_ENABLED = process.env.NEXT_PUBLIC_ENABLE_GIT_INPUT === "true";

const productStats = [
  { label: "Vuln Checks", value: "90+" },
  { label: "Engines", value: "3 + AI" },
  { label: "Report", value: "Markdown" },
];

const STORAGE_KEY = "scsa_active_task";

function saveTask(task: SubmittedTask) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(task)); } catch {}
}

function clearTask() {
  try { localStorage.removeItem(STORAGE_KEY); } catch {}
}

function loadTask(): SubmittedTask | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as SubmittedTask) : null;
  } catch { return null; }
}

function toDownloadName(inputType: string, inputValue: string): string {
  let name = inputValue;
  if (inputType === "local") name = inputValue.split("/").pop() ?? inputValue;
  if (inputType === "git") {
    try { name = new URL(inputValue).pathname.replace(/^\//, "").replace(/\.git$/, ""); } catch {}
  }
  return `report-${name.replace(/[^a-zA-Z0-9._-]/g, "_").slice(0, 80)}`;
}

/** Write a completed task to history if it's not already there. */
function saveCompletedToHistory(task: SubmittedTask, snapshot: TaskSnapshot): void {
  const url = snapshot.reportUrl ?? task.reportUrl;
  if (!url) return;
  const existing = loadHistory();
  if (existing.some((e) => e.taskId === task.taskId)) return; // already saved
  const summary = snapshot.result?.summary as Record<string, unknown> | undefined;
  pushHistory({
    taskId: task.taskId,
    inputType: task.inputType,
    inputValue: task.inputValue,
    reportUrl: url,
    completedAt: snapshot.updatedAt ?? new Date().toISOString(),
    overallRisk: typeof summary?.overall_risk === "string" ? summary.overall_risk : undefined,
  });
}

export default function Home() {
  const [currentTask, setCurrentTask] = useState<SubmittedTask | null>(null);
  const [restoredSnapshot, setRestoredSnapshot] = useState<TaskSnapshot | null>(null);
  const [reportUrl, setReportUrl] = useState<string | null>(null);
  const [reportDownloadName, setReportDownloadName] = useState<string>("report");
  const [pageError, setPageError] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(true);
  const [history, setHistory] = useState<HistoryEntry[]>([]);

  // On mount: merge server-side report history with localStorage history,
  // then check for active task.
  useEffect(() => {
    // History is localStorage-only — each user only sees their own past reports
    setHistory(loadHistory());

    const saved = loadTask();

    if (saved) {
      // Verify the saved task is still valid
      fetch(`/api/task/${saved.taskId}`)
        .then((r) => r.json())
        .then((snapshot: TaskSnapshot & { error?: string }) => {
          if (snapshot.error) { clearTask(); return; }
          if (snapshot.state === "completed") {
            saveCompletedToHistory(saved, snapshot);
            setHistory(loadHistory());
            setCurrentTask(saved);
            setReportUrl(snapshot.reportUrl ?? saved.reportUrl);
          } else if (["waiting", "active", "delayed"].includes(snapshot.state)) {
            setCurrentTask(saved);
            setRestoredSnapshot(snapshot);
          } else {
            clearTask();
          }
        })
        .catch(() => clearTask())
        .finally(() => setRestoring(false));
      return;
    }

    // No localStorage entry — check BullMQ for any active/waiting job
    fetch("/api/tasks/active")
      .then((r) => r.json())
      .then((data: { task: SubmittedTask | null; snapshot?: TaskSnapshot }) => {
        if (!data.task) return;
        saveTask(data.task);
        setCurrentTask(data.task);
        if (data.snapshot) setRestoredSnapshot(data.snapshot);
      })
      .catch(() => {/* ignore, just show empty page */})
      .finally(() => setRestoring(false));
  }, []);


  function resetWorkflow() {
    clearTask();
    setCurrentTask(null);
    setRestoredSnapshot(null);
    setReportUrl(null);
    setPageError(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function handleSubmitted(task: SubmittedTask) {
    saveTask(task);
    setCurrentTask(task);
    setRestoredSnapshot(null);
    setReportUrl(null);
    setPageError(null);
  }

  function handleCompleted(snapshot: TaskSnapshot) {
    const url = snapshot.reportUrl ?? currentTask?.reportUrl ?? null;
    setReportUrl(url);
    if (currentTask) setReportDownloadName(toDownloadName(currentTask.inputType, currentTask.inputValue));
    clearTask();
    window.scrollTo({ top: 0, behavior: "smooth" });

    // Save to history
    if (url && currentTask) {
      const summary = snapshot.result?.summary as Record<string, unknown> | undefined;
      const entry: HistoryEntry = {
        taskId: currentTask.taskId,
        inputType: currentTask.inputType,
        inputValue: currentTask.inputValue,
        reportUrl: url,
        completedAt: new Date().toISOString(),
        overallRisk: typeof summary?.overall_risk === "string" ? summary.overall_risk : undefined,
      };
      pushHistory(entry);
      setHistory(loadHistory());
    }
  }

  function handleHistorySelect(entry: HistoryEntry) {
    clearTask();
    setCurrentTask(null);
    setRestoredSnapshot(null);
    setPageError(null);
    setReportUrl(entry.reportUrl);
    setReportDownloadName(toDownloadName(entry.inputType, entry.inputValue));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  return (
    <main className="min-h-screen relative overflow-hidden">
      <section className="mx-auto flex min-h-screen max-w-7xl flex-col px-6 py-8 md:px-10 md:py-10 animate-slide-up">
        <header className="mb-10 border border-white/[0.06] bg-surface px-6 py-8 md:px-8 relative">
          <div className="flex flex-col gap-10 lg:flex-row lg:items-end">
            {/* Left: headline */}
            <div className="lg:flex-1 space-y-5">
              <div className="inline-flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-text-muted uppercase">
                <span className="w-1 h-1 rounded-full bg-primary flex-shrink-0"></span>
                Smart Contract Security Auditor
              </div>
              <h1 className="font-display text-4xl leading-[1.1] text-white md:text-5xl font-bold tracking-tight">
                Find vulnerabilities
                <span className="block mt-2 text-primary font-bold">before attackers do.</span>
              </h1>
            </div>

            {/* Right: feature rows + stats */}
            <div className="lg:flex-1 lg:pl-10 flex flex-col justify-between gap-8">
              <div className="space-y-4">
                <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-text-subtle">
                  What you get
                </p>
                <ul className="space-y-3">
                  {[
                    { label: "Vulnerability report", desc: "Reentrancy, overflow, access control and 90+ patterns" },
                    { label: "Risk ratings",         desc: "Critical · High · Medium · Low severity breakdown" },
                    { label: "Gas optimizations",    desc: "Actionable suggestions to reduce transaction costs" },
                  ].map(({ label, desc }) => (
                    <li key={label} className="flex items-start gap-3">
                      <span className="mt-1 w-1 h-1 rounded-full bg-primary flex-shrink-0"></span>
                      <div>
                        <p className="text-sm font-medium text-white/80 leading-snug">{label}</p>
                        <p className="text-xs text-white/35 mt-0.5 leading-relaxed">{desc}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="grid grid-cols-3 gap-2">
                {productStats.map((item) => (
                  <article key={item.label} className="surface-hover px-4 py-3 text-center rounded-md">
                    <p className="text-[10px] font-semibold uppercase tracking-[0.1em] text-text-subtle leading-tight">{item.label}</p>
                    <p className="mt-1.5 text-lg font-bold text-white">{item.value}</p>
                  </article>
                ))}
              </div>
            </div>
          </div>
        </header>

        {/* Report view: full width, no sidebar */}
        {reportUrl ? (
          <div className="animate-slide-up">
            <ReportViewer onNewAnalysis={resetWorkflow} reportUrl={reportUrl} downloadName={reportDownloadName} />
          </div>
        ) : (

        <div className="grid gap-10 lg:grid-cols-2">
          <div className="space-y-4">
            {restoring ? null : currentTask ? (
              <div className="animate-slide-up">
                <ProgressPanel
                  key={currentTask.taskId}
                  onComplete={handleCompleted}
                  onFailed={(message) => {
                    clearTask();
                    setPageError(message);
                    setCurrentTask(null);
                  }}
                  onCancel={resetWorkflow}
                  streamUrl={currentTask.streamUrl}
                  taskId={currentTask.taskId}
                  inputType={currentTask.inputType}
                  inputValue={currentTask.inputValue}
                  initialSnapshot={restoredSnapshot ?? undefined}
                />
              </div>
            ) : (
              <section className="workspace-card animate-slide-up" style={{ animationDelay: '0.1s' }}>
                <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <p className="eyebrow">New Audit</p>
                    <h2 className="mt-2 font-display text-3xl font-bold text-white tracking-tight">Start an audit</h2>
                  </div>
                  <div className="rounded border border-white/[0.06] bg-white/[0.02] px-3 py-1.5 text-[11px] font-mono text-text-muted">
                    Slither · Mythril · Solhint · AI
                  </div>
                </div>
                <AnalyzeForm
                  disabled={false}
                  onSubmit={handleSubmitted}
                />
                {pageError ? <p className="status-error mt-4">{pageError}</p> : null}
              </section>
            )}

            {/* History — bottom left */}
            {history.length > 0 && (
              <div className="animate-slide-up">
                <HistoryList entries={history} onSelect={handleHistorySelect} />
              </div>
            )}
          </div>

          <aside className="space-y-4 animate-slide-up" style={{ animationDelay: '0.2s' }}>
            {/* Self-hosted */}
            <div className="workspace-card space-y-4">
              <div>
                <p className="eyebrow">Self-hosted</p>
                <h2 className="mt-0.5 font-display text-xl font-bold text-white">Run it yourself</h2>
              </div>

              {/* Local */}
              <div className="space-y-2">
                <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-text-subtle">Local</p>
                <ol className="space-y-1.5">
                  {[
                    "cp env.example .env  # fill in your key",
                    "docker compose up -d",
                    "open http://localhost:8926",
                  ].map((cmd, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <span className="flex-shrink-0 w-4 h-4 rounded border border-white/[0.08] text-[9px] font-bold text-text-subtle flex items-center justify-center mt-0.5">{i + 1}</span>
                      <code className="text-xs text-primary/80 break-all">{cmd}</code>
                    </li>
                  ))}
                </ol>
              </div>

              {/* Cloud */}
              <div className="space-y-2 pt-3 border-t border-white/[0.05]">
                <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-text-subtle">Cloud (HTTPS)</p>
                <ol className="space-y-1.5">
                  {[
                    "cp env.example .env  # add DOMAIN=yourdomain.com",
                    "docker compose -f docker-compose.cloud.yml up -d",
                    "# Caddy auto-provisions SSL — done",
                  ].map((cmd, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <span className="flex-shrink-0 w-4 h-4 rounded border border-white/[0.08] text-[9px] font-bold text-text-subtle flex items-center justify-center mt-0.5">{i + 1}</span>
                      <code className={`text-xs break-all ${cmd.startsWith("#") ? "text-white/25 italic" : "text-primary/80"}`}>{cmd}</code>
                    </li>
                  ))}
                </ol>
              </div>

              {/* Downloads */}
              <div className="grid grid-cols-2 gap-2 pt-3 border-t border-white/[0.05]">
                {[
                  { href: "/docker-compose.yml",       dl: "docker-compose.yml",       label: "compose (local)" },
                  { href: "/docker-compose.cloud.yml", dl: "docker-compose.cloud.yml", label: "compose (cloud)" },
                  { href: "/env.example",              dl: ".env.example",              label: ".env.example" },
                ].map(({ href, dl, label }) => (
                  <a
                    key={dl}
                    href={href}
                    download={dl}
                    className="flex items-center justify-center gap-1.5 rounded border border-white/[0.06] bg-white/[0.02] px-2 py-2 text-[11px] font-medium text-text-muted hover:border-primary/40 hover:text-primary transition-colors duration-150"
                  >
                    <svg className="w-3 h-3 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5 5-5M12 15V3" />
                    </svg>
                    {label}
                  </a>
                ))}
              </div>
            </div>

            {/* Capabilities */}
            <div className="workspace-card space-y-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="eyebrow">Capabilities</p>
                  <h2 className="font-display text-xl font-bold text-white mt-0.5">What gets analyzed</h2>
                </div>
                <span className="status-pill status-success">
                  ready
                </span>
              </div>

              <div className="space-y-2">
                {capabilities.map((item) => (
                  <article key={item.text} className="flex items-start gap-3 rounded border border-white/[0.04] bg-white/[0.01] px-3 py-2.5">
                    <span className="mt-0.5 w-1 h-1 rounded-full bg-primary flex-shrink-0"></span>
                    <p className="text-xs font-medium text-text-muted leading-relaxed">{item.text}</p>
                  </article>
                ))}
              </div>
            </div>

            {/* How it works */}
            <div className="workspace-card space-y-4">
              <div>
                <p className="eyebrow">How it works</p>
                <h2 className="mt-0.5 font-display text-xl font-bold text-white">Three steps to a full audit</h2>
              </div>
              <div className="space-y-3 text-xs font-medium text-text-muted leading-relaxed">
                <p className="flex items-start gap-2.5">
                  <span className="flex-shrink-0 w-4 h-4 rounded border border-white/[0.1] text-[9px] font-bold text-primary flex items-center justify-center mt-0.5">1</span>
                  <span><strong className="text-white/70">Submit</strong> — paste a contract address, a GitHub repo URL, or a local file path.</span>
                </p>
                <p className="flex items-start gap-2.5">
                  <span className="flex-shrink-0 w-4 h-4 rounded border border-white/[0.1] text-[9px] font-bold text-primary flex items-center justify-center mt-0.5">2</span>
                  <span><strong className="text-white/70">Analyze</strong> — static analysis, symbolic execution, and AI review run in parallel with live progress tracking.</span>
                </p>
                <p className="flex items-start gap-2.5">
                  <span className="flex-shrink-0 w-4 h-4 rounded border border-white/[0.1] text-[9px] font-bold text-primary flex items-center justify-center mt-0.5">3</span>
                  <span><strong className="text-white/70">Review</strong> — read the report in-browser or download it as Markdown to share with your team.</span>
                </p>
              </div>
            </div>

          </aside>
        </div>

        )} {/* end reportUrl ternary */}
      </section>
    </main>
  );
}
