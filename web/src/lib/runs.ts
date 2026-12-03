/**
 * Resumable runs: swarm runs that stopped before finishing (server
 * restart, stop, failure, out of rounds) and can be continued from
 * their last saved round. Backed by ``GET /api/runs/resumable``; a run
 * is resumed over the WebSocket (see ``resumeRun`` in ``useSwarm``).
 */
import { API_BASE_URL } from "@/hooks/useSwarm";

export type ResumableStatus = "interrupted" | "stopped" | "failed";

export interface ResumableRun {
  run_id: string;
  goal: string;
  status: ResumableStatus;
  round: number;
  max_rounds: number;
  tasks_done: number;
  tasks_total: number;
  files: number;
  updated_at: string | null;
}

export async function fetchResumableRuns(signal?: AbortSignal): Promise<ResumableRun[]> {
  const res = await fetch(`${API_BASE_URL}/api/runs/resumable`, {
    credentials: "include",
    headers: { Accept: "application/json" },
    signal,
  });
  // 401/403: not signed in with an account (API-key sessions have no
  // run history of their own). That is "nothing to resume", not an error.
  if (res.status === 401 || res.status === 403) return [];
  if (!res.ok) throw new Error(`fetchResumableRuns: HTTP ${res.status}`);
  const body = (await res.json()) as { items?: ResumableRun[] };
  return body.items ?? [];
}

const STATUS_LABEL: Record<ResumableStatus, string> = {
  interrupted: "서버 재시작으로 중단됨",
  stopped: "중지됨",
  failed: "오류로 중단됨",
};

export function describeRunStatus(status: string): string {
  return STATUS_LABEL[status as ResumableStatus] ?? status;
}
