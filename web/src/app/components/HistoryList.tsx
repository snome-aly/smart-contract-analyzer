"use client";

export interface HistoryEntry {
  taskId: string;
  inputType: string;
  inputValue: string;
  reportUrl: string;
  completedAt: string; // ISO string
  overallRisk?: string;
}

const HISTORY_KEY = "scsa_history";
const MAX_HISTORY = 5;

export function loadHistory(): HistoryEntry[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY);
    return raw ? (JSON.parse(raw) as HistoryEntry[]) : [];
  } catch { return []; }
}

export function pushHistory(entry: HistoryEntry): void {
  try {
    const prev = loadHistory().filter((h) => h.taskId !== entry.taskId);
    const next = [entry, ...prev].slice(0, MAX_HISTORY);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(next));
  } catch {}
}

function formatTarget(inputType: string, inputValue: string): string {
  if (inputType === "onchain") {
    return inputValue.length > 14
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

function formatDate(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) +
      " " + d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  } catch { return ""; }
}

const RISK_STYLES: Record<string, string> = {
  Critical: "text-red-400 border-red-400/30 bg-red-400/10",
  High:     "text-orange-400 border-orange-400/30 bg-orange-400/10",
  Medium:   "text-yellow-500 border-yellow-500/30 bg-yellow-500/10",
  Low:      "text-primary border-primary/30 bg-primary/10",
  Info:     "text-text-muted border-white/[0.06] bg-white/[0.02]",
};

export default function HistoryList({
  entries,
  onSelect,
}: {
  entries: HistoryEntry[];
  onSelect: (entry: HistoryEntry) => void;
}) {
  if (entries.length === 0) return null;

  return (
    <div className="workspace-card space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="eyebrow">Scan History</p>
          <h2 className="mt-1 font-display text-2xl font-bold text-white">Recent reports</h2>
        </div>
        <span className="text-xs font-mono text-white/30">{entries.length}/{MAX_HISTORY}</span>
      </div>

      <ul className="space-y-2">
        {entries.map((entry) => {
          const riskStyle = RISK_STYLES[entry.overallRisk ?? "Info"] ?? RISK_STYLES["Info"];
          return (
            <li key={entry.taskId} className="rounded border border-white/[0.04] bg-white/[0.01] hover:bg-white/[0.03] hover:border-white/[0.07] transition-all duration-150 group/item overflow-hidden">
              {/* Timestamp bar */}
              <div className="flex items-center gap-1.5 px-4 pt-2.5 pb-1">
                <span className="w-1 h-1 rounded-full bg-primary/60 flex-shrink-0" />
                <span className="text-[10px] font-mono text-white/35 tracking-wide">
                  {formatDate(entry.completedAt)}
                </span>
              </div>

              <div className="flex items-center gap-2 px-4 pb-3">
                {/* Clickable info area */}
                <button
                  onClick={() => onSelect(entry)}
                  className="min-w-0 flex-1 text-left"
                >
                  <p className="text-sm font-semibold text-white/80 truncate group-hover/item:text-white transition-colors">
                    {formatTarget(entry.inputType, entry.inputValue)}
                  </p>
                  <p className="mt-0.5 text-xs text-white/30 font-mono truncate">
                    {entry.inputValue}
                  </p>
                </button>

                {/* Right: risk badge + download */}
                <div className="flex-shrink-0 flex flex-col items-end gap-1.5">
                  {entry.overallRisk && (
                    <span className={`text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full border ${riskStyle}`}>
                      {entry.overallRisk}
                    </span>
                  )}
                  <a
                    href={`${entry.reportUrl}?filename=report-${formatTarget(entry.inputType, entry.inputValue)}`}
                    download
                    onClick={(e) => e.stopPropagation()}
                    title="Download report"
                    className="text-text-subtle hover:text-primary transition-colors"
                  >
                    <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5 5-5M12 15V3" />
                    </svg>
                  </a>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
