/**
 * ResumableRuns: lists unfinished runs from the API and hands the chosen
 * run id to the caller.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import ResumableRuns from "@/components/ResumableRuns";

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async (...args: [string, RequestInit?]) => {
    void args;
    return { ok: status >= 200 && status < 300, status, json: async () => body };
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const RUN = {
  run_id: "abc123",
  goal: "Build a todo API",
  status: "interrupted",
  round: 4,
  max_rounds: 12,
  tasks_done: 2,
  tasks_total: 5,
  files: 3,
  updated_at: null,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("<ResumableRuns />", () => {
  it("shows a run and resumes it by id", async () => {
    const fetchFn = mockFetch(200, { items: [RUN] });
    const onResume = vi.fn();
    render(<ResumableRuns enabled onResume={onResume} />);

    expect(await screen.findByText("Build a todo API")).toBeInTheDocument();
    expect(screen.getByText(/서버 재시작으로 중단됨 · 라운드 4 · 태스크 2\/5 · 파일 3/)).toBeInTheDocument();
    expect(String(fetchFn.mock.calls[0][0])).toContain("/api/runs/resumable");

    await userEvent.click(screen.getByRole("button", { name: "이어하기" }));
    expect(onResume).toHaveBeenCalledWith("abc123");
    // One resume at a time: the button locks once pressed.
    expect(screen.getByRole("button", { name: "이어가는 중…" })).toBeDisabled();
  });

  it("renders nothing when there is nothing to resume", async () => {
    const fetchFn = mockFetch(200, { items: [] });
    const { container } = render(<ResumableRuns enabled onResume={() => {}} />);
    await waitFor(() => expect(fetchFn).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("treats 401 as no runs, and does not fetch while disabled", async () => {
    const fetchFn = mockFetch(401, {});
    const { container, rerender } = render(<ResumableRuns enabled={false} onResume={() => {}} />);
    expect(fetchFn).not.toHaveBeenCalled();
    rerender(<ResumableRuns enabled onResume={() => {}} />);
    await waitFor(() => expect(fetchFn).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
