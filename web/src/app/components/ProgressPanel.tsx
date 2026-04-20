"use client";

import { useEffect, useRef, useState } from "react";

export interface TaskSnapshot {
  taskId: string;
  state: string;
  status: string;
  progress: number;
  currentStep: string;
  currentNode?: string;
  updatedAt?: string;
  reportUrl?: string;
  result?: {
    reportUrl?: string;
    summary?: Record<string, unknown>;
  };
  error?: string;
}

const PIPELINE_STEPS = [
  { id: "routing",     label: "Routing input"                                  },
  { id: "loading",     label: "Loading / fetching contract"                    },
  { id: "tool_scan",   label: "Static analysis  ·  Slither · Mythril · Solhint"},
  { id: "llm_analyze", label: "LLM deep security analysis"                     },
  { id: "gas_analyze", label: "Gas optimization analysis"                      },
  { id: "reporting",   label: "Generating report"                              },
] as const;

const NODE_DONE_MAP: Record<string, number> = {
  routing:     0,
  loading:     1,
  tool_scan:   2,
  pre_llm:     2,
  llm_analyze: 3,
  pre_gas:     3,
  gas_analyze: 4,
  reporting:   5,
};

function fmtElapsed(secs: number): string {
  if (secs < 60) return `${Math.round(secs)}s`;
  const m = Math.floor(secs / 60);
  const s = Math.round(secs % 60);
  return s > 0 ? `${m}m ${s}s` : `${m}m`;
}

function activeStepIndex(snapshot: TaskSnapshot): number {
  if (snapshot.state === "completed") return PIPELINE_STEPS.length;
  if (!snapshot.currentNode) return 0;
  const doneIdx = NODE_DONE_MAP[snapshot.currentNode] ?? -1;
  if (doneIdx >= PIPELINE_STEPS.length - 1) return PIPELINE_STEPS.length;
  return doneIdx + 1;
}

function formatTarget(inputType: string, inputValue: string): string {
  if (inputType === "onchain") {
    return inputValue.length > 12
      ? `${inputValue.slice(0, 6)}…${inputValue.slice(-4)}`
      : inputValue;
  }
  if (inputType === "local") {
    return inputValue.split("/").pop() ?? inputValue;
  }
  if (inputType === "git") {
    try { return new URL(inputValue).pathname.replace(/^\//, "").replace(/\.git$/, ""); }
    catch { return inputValue; }
  }
  return inputValue;
}

export default function ProgressPanel({
  taskId,
  streamUrl,
  inputType,
  inputValue,
  onComplete,
  onFailed,
  onCancel,
  initialSnapshot,
}: {
  taskId: string;
  streamUrl: string;
  inputType: string;
  inputValue: string;
  onComplete: (snapshot: TaskSnapshot) => void;
  onFailed: (message: string) => void;
  onCancel: () => void;
  initialSnapshot?: TaskSnapshot;
}) {
  const [snapshot, setSnapshot] = useState<TaskSnapshot>(
    initialSnapshot ?? {
      taskId,
      state: "waiting",
      status: "queued",
      progress: 0,
      currentStep: "Waiting for the engine worker to claim the job.",
      currentNode: "",
    }
  );
  const [transportError, setTransportError] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());
  const [cancelling, setCancelling] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);

  const stepStartTimes = useRef<Record<string, number>>({});
  const stepDurations  = useRef<Record<string, number>>({});

  // Persist timing key per task so it survives page refresh
  const timingKey = `scsa_timing_${taskId}`;

  // Load saved timings from localStorage on mount
  useEffect(() => {
    try {
      const saved = localStorage.getItem(timingKey);
      if (saved) {
        const { starts, durations } = JSON.parse(saved) as {
          starts?: Record<string, number>;
          durations?: Record<string, number>;
        };
        if (starts)    stepStartTimes.current = starts;
        if (durations) stepDurations.current  = durations;
      }
    } catch {}
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskId]);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const activeIdx = activeStepIndex(snapshot);

  // Record start time when a step becomes active; record duration when it completes.
  // Persist both to localStorage so timings survive page refresh.
  useEffect(() => {
    if (activeIdx < PIPELINE_STEPS.length) {
      const stepId = PIPELINE_STEPS[activeIdx].id;
      if (!stepStartTimes.current[stepId]) {
        stepStartTimes.current[stepId] = Date.now();
      }
    }
    // The step that just completed is activeIdx - 1
    const justDoneIdx = activeIdx - 1;
    if (justDoneIdx >= 0) {
      const doneId = PIPELINE_STEPS[justDoneIdx].id;
      const start  = stepStartTimes.current[doneId];
      if (start && !stepDurations.current[doneId]) {
        stepDurations.current[doneId] = (Date.now() - start) / 1000;
      }
    }
    // Persist updated timings
    try {
      localStorage.setItem(timingKey, JSON.stringify({
        starts:    stepStartTimes.current,
        durations: stepDurations.current,
      }));
    } catch {}
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeIdx]);

  useEffect(() => {
    let active = true;
    const source = new EventSource(streamUrl);

    const applySnapshot = (value: TaskSnapshot) => { if (active) setSnapshot(value); };
    const parseEvent = (e: MessageEvent<string>) => {
      try { return JSON.parse(e.data) as TaskSnapshot; } catch { return null; }
    };

    source.onmessage = (e) => { const v = parseEvent(e); if (v) applySnapshot(v); };
    source.addEventListener("snapshot", (e) => { const v = parseEvent(e as MessageEvent<string>); if (v) applySnapshot(v); });
    source.addEventListener("complete", (e) => {
      const v = parseEvent(e as MessageEvent<string>);
      if (!v) return;
      applySnapshot(v);
      active = false;
      source.close();
      try { localStorage.removeItem(timingKey); } catch {}
      onComplete(v);
    });
    source.addEventListener("failed", (e) => {
      const v = parseEvent(e as MessageEvent<string>);
      source.close();
      active = false;
      try { localStorage.removeItem(timingKey); } catch {}
      if (v) { applySnapshot(v); onFailed(v.error || "Analysis failed."); }
      else onFailed("Analysis failed.");
    });
    source.onerror = () => { if (active) setTransportError("Realtime stream disconnected. Refresh to retry."); };

    return () => { active = false; source.close(); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onComplete, onFailed, streamUrl]);

  const isDone = snapshot.state === "completed";

  // Total elapsed since first step started
  const firstStart = stepStartTimes.current[PIPELINE_STEPS[0].id];
  const totalElapsed = firstStart ? (now - firstStart) / 1000 : 0;

  async function handleCancel() {
    if (!confirmCancel) { setConfirmCancel(true); return; }
    setCancelling(true);
    try {
      await fetch(`/api/task/${taskId}`, { method: "DELETE" });
      try { localStorage.removeItem(timingKey); } catch {}
      onCancel();
    } catch {
      setCancelling(false);
      setConfirmCancel(false);
    }
  }

  return (
    <section className="workspace-card space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <p className="eyebrow">Live Pipeline · Task #{taskId}</p>
          <h2 className="font-display text-2xl text-white font-bold truncate max-w-sm" title={inputValue}>
            {formatTarget(inputType, inputValue)}
          </h2>
          <p className="text-xs text-white/40 font-mono">{inputValue}</p>
        </div>
        <div className="flex items-center gap-3">
          <span className={`status-pill status-${snapshot.state}`}>{snapshot.state}</span>
          {!isDone && (
            <button
              onClick={handleCancel}
              disabled={cancelling}
              onBlur={() => setConfirmCancel(false)}
              className={`text-xs px-3 py-1.5 rounded-lg border transition-all duration-200 font-medium ${
                confirmCancel
                  ? "border-red-500/60 bg-red-500/15 text-red-400 hover:bg-red-500/25"
                  : "border-white/10 bg-white/5 text-white/40 hover:border-white/20 hover:text-white/70"
              }`}
            >
              {cancelling ? "Cancelling…" : confirmCancel ? "Confirm cancel?" : "Cancel"}
            </button>
          )}
        </div>
      </div>

      {/* Step list */}
      <ol className="space-y-2">
        {PIPELINE_STEPS.map((step, idx) => {
          const isCompleted = isDone || idx < activeIdx;
          const isActive    = !isDone && idx === activeIdx;
          const isPending   = !isDone && idx > activeIdx;

          const startTime  = stepStartTimes.current[step.id];
          const elapsedSec = startTime ? (now - startTime) / 1000 : 0;
          const duration   = stepDurations.current[step.id];

          return (
            <li
              key={step.id}
              className={[
                "flex items-center gap-3 rounded px-3 py-2.5 transition-all duration-200",
                isActive
                  ? "border border-primary/20 bg-primary/[0.04]"
                  : isCompleted
                  ? "border border-white/[0.04] bg-white/[0.01]"
                  : "border border-white/[0.03] bg-transparent opacity-50",
              ].join(" ")}
            >
              {/* Icon */}
              <div className="flex-shrink-0 w-5 h-5 flex items-center justify-center">
                {isCompleted ? (
                  <svg className="w-4 h-4 text-primary" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                  </svg>
                ) : isActive ? (
                  <span className="w-3.5 h-3.5 rounded-full border-2 border-primary border-t-transparent animate-spin block" />
                ) : (
                  <span className="w-2 h-2 rounded-full border border-white/30 block" />
                )}
              </div>

              {/* Label */}
              <div className="flex-1 min-w-0">
                <p className={`text-sm font-medium leading-snug ${
                  isActive ? "text-primary" : isCompleted ? "text-white/70" : "text-white/35"
                }`}>
                  {step.label}
                </p>
              </div>

              {/* Right badge */}
              <div className="flex-shrink-0 text-xs tabular-nums">
                {isCompleted && duration !== undefined && (
                  <span className="text-white/25">{fmtElapsed(duration)}</span>
                )}
                {isActive && elapsedSec > 1 && (
                  <span className="text-primary/60">{fmtElapsed(elapsedSec)}</span>
                )}
                {isPending && (
                  <span className="flex gap-0.5 items-center">
                    {[0, 1, 2].map((i) => (
                      <span
                        key={i}
                        className="w-0.5 h-0.5 rounded-full bg-white/20"
                        style={{ animationDelay: `${i * 200}ms` }}
                      />
                    ))}
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ol>

      {/* Time expectation hint — only while running */}
      {!isDone && (
        <div className="rounded border border-yellow-700/20 bg-yellow-900/5 px-4 py-3 text-xs text-yellow-200/50 leading-relaxed">
          <span className="font-semibold text-yellow-200/70">Estimated time: </span>
          3–8 minutes per contract file. AI analysis is the longest step — keep this tab open.
        </div>
      )}

      {/* Footer */}
      <div className="flex items-center justify-between text-xs">
        <span className="text-white/30">
          {isDone ? "All steps complete" : "Analysis in progress"}
        </span>
        {totalElapsed > 1 && (
          <span className={isDone ? "text-primary font-medium" : "text-white/40"}>
            {isDone ? `Completed in ${fmtElapsed(totalElapsed)}` : `${fmtElapsed(totalElapsed)} elapsed`}
          </span>
        )}
      </div>

      {transportError && <p className="status-error">{transportError}</p>}
      {snapshot.error   && <p className="status-error">{snapshot.error}</p>}
    </section>
  );
}
