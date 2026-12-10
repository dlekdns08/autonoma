"use client";

import { useEffect, useState } from "react";
import { describeRunStatus, fetchResumableRuns, type ResumableRun } from "@/lib/runs";

interface Props {
  /** Signed in and the socket is open: resuming is possible. */
  enabled: boolean;
  onResume: (runId: string) => void;
}

/**
 * Lists the caller's unfinished runs on the idle screen with a button
 * to continue each from its last saved round. Renders nothing when
 * there is nothing to resume.
 */
export default function ResumableRuns({ enabled, onResume }: Props) {
  const [runs, setRuns] = useState<ResumableRun[]>([]);
  const [resuming, setResuming] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const ctrl = new AbortController();
    fetchResumableRuns(ctrl.signal)
      .then(setRuns)
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== "AbortError") {
          console.warn("[resumable-runs]", err);
        }
      });
    return () => ctrl.abort();
  }, [enabled]);

  if (!enabled || runs.length === 0) return null;

  return (
    <section
      aria-label="이어할 수 있는 실행"
      className="w-full max-w-lg px-4 font-mono"
    >
      <h2 className="mb-2 text-xs text-white/50">이어할 수 있는 실행</h2>
      <ul className="flex flex-col gap-2">
        {runs.slice(0, 3).map((run) => (
          <li
            key={run.run_id}
            className="flex items-center gap-3 rounded-xl border border-cyan-500/30 bg-slate-900/80 px-4 py-3"
          >
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm text-white" title={run.goal}>
                {run.goal}
              </p>
              <p className="mt-1 text-xs text-white/40">
                {describeRunStatus(run.status)} · 라운드 {run.round} · 태스크{" "}
                {run.tasks_done}/{run.tasks_total} · 파일 {run.files}
              </p>
            </div>
            <button
              type="button"
              disabled={resuming !== null}
              onClick={() => {
                setResuming(run.run_id);
                onResume(run.run_id);
              }}
              className="shrink-0 rounded-lg border border-cyan-400/50 px-3 py-2 text-xs font-bold text-cyan-200 transition-colors hover:bg-cyan-500/20 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {resuming === run.run_id ? "이어가는 중…" : "이어하기"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
