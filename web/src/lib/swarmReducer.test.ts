/**
 * reduceSwarmState is pure: these tests need no React, socket or audio.
 */
import { describe, expect, it } from "vitest";

import { INITIAL_STATE, reduceSwarmState } from "@/lib/swarmReducer";
import type { SwarmState } from "@/lib/types";

function apply(events: Array<[string, Record<string, unknown>]>, from: SwarmState = INITIAL_STATE) {
  return events.reduce((s, [e, d]) => reduceSwarmState(s, e, d), from);
}

describe("reduceSwarmState", () => {
  it("does not mutate the previous state", () => {
    const frozen = Object.freeze({ ...INITIAL_STATE, agents: Object.freeze([]) as never });
    const next = reduceSwarmState(frozen, "agent.spawned", { name: "Coder", role: "coder" });
    expect(next).not.toBe(frozen);
    expect(frozen.agents).toHaveLength(0);
    expect(next.agents).toHaveLength(1);
  });

  it("tracks the run lifecycle", () => {
    const s = apply([
      ["swarm.started", { max_rounds: 12 }],
      ["swarm.round", { round: 3, max_rounds: 12, sky: "dusk" }],
    ]);
    expect(s).toMatchObject({ status: "running", round: 3, max_rounds: 12, sky: "dusk" });

    const done = reduceSwarmState(s, "swarm.finished", { final_answer: "shipped" });
    expect(done).toMatchObject({ status: "finished", final_answer: "shipped" });
    expect(reduceSwarmState(done, "swarm.reset", {})).toEqual(INITIAL_STATE);
  });

  it("adds a spawned agent once and colours it by role", () => {
    const s = apply([
      ["agent.spawned", { name: "Tess", role: "QA tester", emoji: "🧪" }],
      ["agent.spawned", { name: "Tess", role: "QA tester" }],
      ["agent.spawned", { role: "nameless" }],
    ]);
    expect(s.agents).toHaveLength(1);
    expect(s.agents[0]).toMatchObject({ name: "Tess", emoji: "🧪", color: "red", level: 1 });
  });

  it("bumps speechSeq for a new line but not for a repeat of the same line", () => {
    const base = apply([["agent.spawned", { name: "Coder", role: "coder" }]]);
    const once = reduceSwarmState(base, "agent.speech", { agent: "Coder", text: "hello" });
    expect(once.agents[0]).toMatchObject({ speech: "hello", speechSeq: 1 });
    const again = reduceSwarmState(once, "agent.speech", { agent: "Coder", text: "hello" });
    expect(again.agents[0].speechSeq).toBe(1);
    const next = reduceSwarmState(again, "agent.speech", { agent: "Coder", text: "bye" });
    expect(next.agents[0]).toMatchObject({ speech: "bye", speechSeq: 2 });
  });

  it("updates state and mood only for the named agent", () => {
    const base = apply([
      ["agent.spawned", { name: "A", role: "coder" }],
      ["agent.spawned", { name: "B", role: "coder" }],
    ]);
    const s = apply(
      [
        ["agent.state", { agent: "A", state: "working" }],
        ["agent.mood", { agent: "B", mood: "tired" }],
        ["agent.mood", { agent: "A" }],
      ],
      base,
    );
    expect(s.agents.find((a) => a.name === "A")).toMatchObject({ state: "working", mood: "happy" });
    expect(s.agents.find((a) => a.name === "B")).toMatchObject({ state: "idle", mood: "tired" });
  });

  it("replaces state from a snapshot and keeps known cookie positions", () => {
    const withCookie = reduceSwarmState(INITIAL_STATE, "fortune.given", {
      agent: "Coder",
      fortune: "ship it",
    });
    expect(withCookie.cookies).toHaveLength(1);
    const placed = withCookie.cookies[0];
    // Same recipient always lands on the same tile.
    const twin = reduceSwarmState(INITIAL_STATE, "fortune.given", { agent: "Coder", fortune: "x" });
    expect({ x: twin.cookies[0].x, y: twin.cookies[0].y }).toEqual({ x: placed.x, y: placed.y });

    const snap = reduceSwarmState(withCookie, "snapshot", {
      status: "running",
      goal: "build",
      round: 4,
      agents: [{ name: "Coder" }],
      cookies: [{ recipient: "Coder", fortune: "ship it" }],
      boss: null,
    });
    expect(snap).toMatchObject({ status: "running", goal: "build", round: 4, boss: null });
    expect(snap.cookies[0]).toBe(placed);
    expect(snap.agents).toHaveLength(1);
  });

  it("ignores a second cookie for the same recipient and clears the boss", () => {
    const s = apply([
      ["fortune.given", { agent: "Coder", fortune: "one" }],
      ["fortune.given", { agent: "Coder", fortune: "two" }],
      ["boss.appeared", { name: "Bug", hp: 50, max_hp: 50 }],
    ]);
    expect(s.cookies).toHaveLength(1);
    expect(s.cookies[0].fortune).toBe("one");
    expect(s.boss).not.toBeNull();
    expect(reduceSwarmState(s, "boss.escaped", {}).boss).toBeNull();
  });

  it("leaves the content unchanged for an event it has no case for", () => {
    const base = apply([["swarm.started", { max_rounds: 5 }]]);
    expect(reduceSwarmState(base, "director.hint", { text: "hi" })).toEqual(base);
  });
});
