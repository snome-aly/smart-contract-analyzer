"use client";

import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export default function ReportViewer({
  reportUrl,
  onNewAnalysis,
  downloadName = "report",
}: {
  reportUrl: string;
  onNewAnalysis: () => void;
  downloadName?: string;
}) {
  const [markdown, setMarkdown] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    fetch(reportUrl, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error("Unable to load Markdown report.");
        }
        return response.text();
      })
      .then((content) => setMarkdown(content))
      .catch((caughtError) => {
        if (controller.signal.aborted) {
          return;
        }
        setError(caughtError instanceof Error ? caughtError.message : "Unable to load report.");
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [reportUrl]);

  return (
    <section className="workspace-card space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="eyebrow">Rendered Report</p>
          <h2 className="font-display text-3xl text-white font-bold">Markdown Output</h2>
        </div>

        <div className="flex flex-wrap gap-3">
          <a
            className="secondary-button"
            href={`${reportUrl}?filename=${encodeURIComponent(downloadName)}`}
            download
          >
            Download Markdown
          </a>
          <button className="launch-button" onClick={onNewAnalysis} type="button">
            New Analysis
          </button>
        </div>
      </div>

      {loading ? <p className="text-sm text-text-muted">Fetching report artifact...</p> : null}
      {error ? <p className="status-error">{error}</p> : null}

      {!loading && !error ? (
        <div className="report-body">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{markdown}</ReactMarkdown>
        </div>
      ) : null}
    </section>
  );
}
