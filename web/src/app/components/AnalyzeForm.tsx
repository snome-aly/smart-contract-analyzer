"use client";

import { FormEvent, useState } from "react";

type InputType = "onchain" | "git" | "local";

const GIT_INPUT_ENABLED = process.env.NEXT_PUBLIC_ENABLE_GIT_INPUT === "true";
const LOCAL_INPUT_ENABLED = process.env.NEXT_PUBLIC_ENABLE_LOCAL_INPUT === "true";

interface AnalyzeResponse {
  taskId: string;
  status: string;
  taskUrl: string;
  streamUrl: string;
  reportUrl: string;
}

export interface SubmittedTask {
  taskId: string;
  taskUrl: string;
  streamUrl: string;
  reportUrl: string;
  inputType: InputType;
  inputValue: string;
}

export default function AnalyzeForm({
  disabled,
  onSubmit,
}: {
  disabled: boolean;
  onSubmit: (task: SubmittedTask) => void;
}) {
  const [inputType, setInputType] = useState<InputType>("onchain");
  const [inputValue, setInputValue] = useState("");

  function handleInputTypeChange(type: InputType) {
    setInputType(type);
    if (type === "local") {
      setInputValue(process.env.NEXT_PUBLIC_DEMO_CONTRACT_PATH ?? "/app/test_contracts/VulnerableVault.sol");
    } else {
      setInputValue("");
    }
  }
  const [network, setNetwork] = useState("mainnet");
  const [checkpoint, setCheckpoint] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const placeholder =
    inputType === "git"
      ? "https://github.com/OpenZeppelin/openzeppelin-contracts"
      : inputType === "local"
      ? "/absolute/path/to/contract.sol"
      : "0xdAC17F958D2ee523a2206206994597C13D831ec7";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);

    try {
      const response = await fetch("/api/analyze", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          inputType,
          inputValue: inputValue.trim(),
          network,
          checkpoint,
        }),
      });

      const payload = (await response.json()) as Partial<AnalyzeResponse> & { error?: string };
      if (!response.ok || !payload.taskId || !payload.taskUrl || !payload.streamUrl || !payload.reportUrl) {
        throw new Error(payload.error || "Unable to enqueue analysis task.");
      }

      onSubmit({
        taskId: payload.taskId,
        taskUrl: payload.taskUrl,
        streamUrl: payload.streamUrl,
        reportUrl: payload.reportUrl,
        inputType,
        inputValue: inputValue.trim(),
      });
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Unable to submit analysis.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="workspace-card space-y-4" onSubmit={handleSubmit}>
      {/* Mode chips — fixed height via min-h so switching doesn't resize the row */}
      <div className="flex flex-wrap gap-3">
        {[
          { value: "onchain", label: "On-chain Contract", hint: "Analyze a verified contract by address." },
          ...(GIT_INPUT_ENABLED  ? [{ value: "git",   label: "Git Repository", hint: "Scan a public GitHub repository."      }] : []),
          ...(LOCAL_INPUT_ENABLED ? [{ value: "local", label: "Local File",     hint: "Analyze a local .sol file by path."   }] : []),
        ].map((option) => {
          const selected = inputType === option.value;
          return (
            <button
              key={option.value}
              className={`mode-chip min-h-[4rem] ${selected ? "mode-chip-active" : ""}`}
              disabled={disabled || submitting}
              onClick={() => handleInputTypeChange(option.value as InputType)}
              type="button"
            >
              <span className="block text-sm font-semibold">{option.label}</span>
              <span className="mt-1 block text-xs leading-5 opacity-80">{option.hint}</span>
            </button>
          );
        })}
      </div>

      {/* Analysis Target + inline Network */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="field-label">Analysis Target</span>
          <select
            aria-label="Network"
            className={`rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-xs text-white/70 outline-none transition-opacity duration-200 focus:border-primary/50 focus:text-white ${
              inputType === "onchain" ? "opacity-100" : "opacity-0 pointer-events-none"
            }`}
            disabled={disabled || submitting || inputType !== "onchain"}
            onChange={(event) => setNetwork(event.target.value)}
            value={network}
          >
            <option value="mainnet">Mainnet</option>
            <option value="sepolia">Sepolia</option>
          </select>
        </div>
        <input
          className="field-input"
          disabled={disabled || submitting}
          onChange={(event) => setInputValue(event.target.value)}
          placeholder={placeholder}
          value={inputValue}
        />
      </div>

      {/* Checkpoint row */}
      <label className="checkpoint-toggle">
        <input
          checked={checkpoint}
          disabled={disabled || submitting}
          onChange={(event) => setCheckpoint(event.target.checked)}
          type="checkbox"
        />
        <span>
          <strong>Checkpoint Resume</strong>
          <small>Resume unfinished file-level analysis automatically.</small>
        </span>
      </label>

      {error ? <p className="status-error">{error}</p> : null}

      <div className="flex justify-end">
        <button
          className="launch-button"
          disabled={disabled || submitting || !inputValue.trim()}
          type="submit"
        >
          {submitting ? "Queueing..." : "Start Analysis"}
        </button>
      </div>
    </form>
  );
}
