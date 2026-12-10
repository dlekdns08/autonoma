/**
 * Pure state transitions for the swarm view.
 *
 * ``reduceSwarmState(prev, event, data)`` maps one server event onto the
 * next ``SwarmState``. It has no side effects (no sockets, audio, toasts
 * or timers), so it can be unit-tested without React and is safe for
 * React to invoke twice in StrictMode. ``useSwarm`` owns everything
 * else: the connection, auth, toasts and voice.
 *
 * Moved verbatim out of the ``setState`` updater in ``useSwarm.ts``.
 */
import type {
  AgentData,
  BossData,
  CookieData,
  FileEntry,
  RelationshipData,
  SwarmState,
  TaskData,
} from "@/lib/types";

export const INITIAL_STATE: SwarmState = {
  status: "idle",
  project_name: "",
  goal: "",
  round: 0,
  max_rounds: 0,
  agents: [],
  tasks: [],
  files: [],
  sky: "",
  events: [],
  boss: null,
  cookies: [],
  epilogue: "",
  leaderboard: "",
  multiverse: "",
  graveyard: "",
  relationships: [],
  final_answer: "",
  completed: false,
  incompleteReason: "",
};

/** Pick a placement for a fortune cookie inside one of the three HQ rooms.
 *  We pick a spot away from the exact centre so the cookie doesn't vanish
 *  under an agent standing still. */
function pickCookieSpot(recipient: string): { x: number; y: number } {
  // Hash the recipient name so multiple cookies don't pile on the same tile.
  let h = 0;
  for (let i = 0; i < recipient.length; i++) {
    h = (h * 31 + recipient.charCodeAt(i)) | 0;
  }
  const rooms: Array<[number, number, number, number]> = [
    [8, 30, 58, 78], // coder-lab (minX, maxX, minY, maxY)
    [45, 60, 58, 78], // war-room
    [75, 95, 58, 78], // design lounge
  ];
  const room = rooms[Math.abs(h) % rooms.length];
  const xSpan = room[1] - room[0];
  const ySpan = room[3] - room[2];
  const x = room[0] + ((Math.abs(h >> 3) % 1000) / 1000) * xSpan;
  const y = room[2] + ((Math.abs(h >> 9) % 1000) / 1000) * ySpan;
  return { x, y };
}

function roleToColor(role: string): string {
  const r = role.toLowerCase();
  if (r.includes("director") || r.includes("lead")) return "yellow";
  if (r.includes("test") || r.includes("qa") || r.includes("verif")) return "red";
  if (r.includes("review") || r.includes("critic")) return "magenta";
  if (r.includes("writ") || r.includes("doc")) return "green";
  if (r.includes("design") || r.includes("architect")) return "blue";
  return "cyan"; // coder default
}

export function reduceSwarmState(
  prev: SwarmState,
  event: string,
  data: Record<string, unknown>,
): SwarmState {
  const next = { ...prev };

  switch (event) {
    case "snapshot": {
      const snapshotBoss = data.boss as
        | (Partial<BossData> & { hp: number; max_hp: number })
        | null
        | undefined;
      const nextBoss: BossData | null = snapshotBoss
        ? {
            name: snapshotBoss.name || "???",
            species: snapshotBoss.species || "unknown",
            level: snapshotBoss.level || 1,
            hp: snapshotBoss.hp,
            max_hp: snapshotBoss.max_hp,
            x: snapshotBoss.x ?? 52,
            y: snapshotBoss.y ?? 54,
            hitSeq: prev.boss?.hitSeq ?? 0,
            lastDamage: 0,
            lastAttacker: "",
          }
        : null;

      const snapshotCookies =
        (data.cookies as Array<{
          recipient: string;
          fortune: string;
        }>) || [];
      const nextCookies: CookieData[] = snapshotCookies.map((c) => {
        const existing = prev.cookies.find(
          (ex) => ex.recipient === c.recipient,
        );
        if (existing) return existing;
        const pos = pickCookieSpot(c.recipient);
        return { recipient: c.recipient, fortune: c.fortune, ...pos };
      });

      return {
        ...prev,
        status: (data.status as SwarmState["status"]) || "idle",
        project_name: (data.project_name as string) || "",
        goal: (data.goal as string) || "",
        round: (data.round as number) || 0,
        agents: (data.agents as AgentData[]) || [],
        tasks: (data.tasks as TaskData[]) || [],
        files: (data.files as FileEntry[]) || [],
        sky: (data.sky as string) || "",
        relationships: (data.relationships as RelationshipData[]) || [],
        final_answer: (data.final_answer as string) || prev.final_answer,
        boss: nextBoss,
        cookies: nextCookies,
      };
    }

    case "swarm.started":
      next.status = "running";
      next.max_rounds = (data.max_rounds as number) || 30;
      break;

    case "swarm.round":
      next.round = (data.round as number) || 0;
      next.max_rounds = (data.max_rounds as number) || next.max_rounds;
      if (data.sky) next.sky = data.sky as string;
      if (data.relationships) next.relationships = data.relationships as RelationshipData[];
      break;

    case "swarm.finished":
      next.status = "finished";
      if (data.final_answer) next.final_answer = data.final_answer as string;
      if (data.epilogue) next.epilogue = data.epilogue as string;
      if (data.leaderboard) next.leaderboard = data.leaderboard as string;
      if (data.multiverse) next.multiverse = data.multiverse as string;
      if (data.graveyard) next.graveyard = data.graveyard as string;
      next.completed = data.completed === true;
      next.incompleteReason =
        typeof data.incomplete_reason === "string" ? data.incomplete_reason : "";
      break;

    case "swarm.reset":
      return INITIAL_STATE;

    case "agent.spawned": {
      const name = data.name as string | undefined;
      if (!name) break;
      if (!prev.agents.find((a) => a.name === name)) {
        const role = (data.role as string) || "general";
        next.agents = [
          ...prev.agents,
          {
            name,
            emoji: (data.emoji as string) || "?",
            role,
            color: roleToColor(role),
            position: { x: 0, y: 0 },
            state: "idle",
            mood: "happy",
            level: 1,
            xp: 0,
            xp_to_next: 50,
          },
        ];
      }
      break;
    }

    case "agent.speech": {
      const agentName = data.agent as string | undefined;
      if (!agentName) break;
      const finalText = data.text as string;
      next.agents = prev.agents.map((a) => {
        if (a.name !== agentName) return a;
        // The streamed tokens already delivered this exact line
        // (done=true) — keep the seq so the bubble doesn't
        // replay its entry animation on the duplicate.
        const sameLine = a.speech === finalText;
        return {
          ...a,
          speech: finalText,
          speechSeq: sameLine ? a.speechSeq ?? 1 : (a.speechSeq ?? 0) + 1,
        };
      });
      break;
    }

    case "agent.state": {
      const agentName = data.agent as string | undefined;
      if (!agentName) break;
      next.agents = prev.agents.map((a) =>
        a.name === agentName
          ? {
              ...a,
              state: (data.state as string) || a.state,
              mood: (data.mood as string) || a.mood,
            }
          : a,
      );
      break;
    }

    case "agent.mood": {
      const agentName = data.agent as string | undefined;
      const moodValue = data.mood as string | undefined;
      if (!agentName || !moodValue) break;
      next.agents = prev.agents.map((a) =>
        a.name === agentName ? { ...a, mood: moodValue } : a,
      );
      break;
    }

    case "agent.level_up": {
      const agentName = data.agent as string | undefined;
      if (!agentName) break;
      next.agents = prev.agents.map((a) =>
        a.name === agentName ? { ...a, level: (data.level as number) || a.level } : a,
      );
      break;
    }

    case "task.assigned":
    case "task.completed": {
      const title = data.title as string | undefined;
      if (!title) break;
      const existingIdx = prev.tasks.findIndex((t) => t.title === title);
      if (existingIdx >= 0) {
        next.tasks = prev.tasks.map((t, i) =>
          i === existingIdx
            ? {
                ...t,
                status: event === "task.completed" ? "done" : "in_progress",
                assigned_to: (data.assigned_to as string) || t.assigned_to,
              }
            : t,
        );
      }
      break;
    }

    case "file.created": {
      const path = data.path as string;
      if (path && !prev.files.some((f) => f.path === path)) {
        next.files = [
          ...prev.files,
          {
            path,
            size: (data.size as number) || 0,
            description: (data.description as string) || "",
            created_by: (data.agent as string) || "",
          },
        ];
      }
      break;
    }

    case "world.clock":
      if (data.sky) next.sky = data.sky as string;
      break;

    case "relationship.update":
      next.relationships = (data.relationships as RelationshipData[]) || prev.relationships;
      break;

    case "boss.appeared": {
      const maxHp = (data.max_hp as number) || (data.hp as number) || 100;
      next.boss = {
        name: (data.name as string) || "???",
        species: (data.species as string) || "unknown",
        level: (data.level as number) || 1,
        hp: (data.hp as number) || maxHp,
        max_hp: maxHp,
        x: (data.x as number) ?? 52,
        y: (data.y as number) ?? 54,
        hitSeq: 0,
        lastDamage: 0,
        lastAttacker: "",
      };
      break;
    }

    case "boss.damage": {
      if (next.boss) {
        let hp = next.boss.hp;
        let maxHp = next.boss.max_hp;
        const damage = (data.damage as number) || 0;
        if (typeof data.hp === "number") {
          hp = data.hp as number;
        } else if (typeof data.message === "string") {
          // Fallback: parse HP from message string if hp field is absent
          const m = (data.message as string).match(/(\d+)\/\d+ HP/);
          if (m) hp = parseInt(m[1], 10);
        }
        if (typeof data.max_hp === "number") maxHp = data.max_hp as number;
        next.boss = {
          ...next.boss,
          hp,
          max_hp: maxHp,
          hitSeq: next.boss.hitSeq + 1,
          lastDamage: damage,
          lastAttacker: (data.agent as string) || "",
        };
      }
      break;
    }

    case "boss.defeated":
    case "boss.escaped":
      next.boss = null;
      break;

    case "fortune.given": {
      const recipient = data.agent as string | undefined;
      const fortune = (data.fortune as string) || "";
      if (recipient && !prev.cookies.find((c) => c.recipient === recipient)) {
        const pos = pickCookieSpot(recipient);
        next.cookies = [...prev.cookies, { recipient, fortune, ...pos }];
      }
      break;
    }

    case "fortune.fulfilled": {
      const recipient = data.agent as string | undefined;
      if (!recipient) break;
      // Mark as opened so Stage can play the poof, then drop after a
      // short delay via an expiry check inside Stage itself.
      next.cookies = prev.cookies.map((c) =>
        c.recipient === recipient ? { ...c, openedAt: Date.now() } : c,
      );
      break;
    }

    case "fortune.pickup": {
      const agentName = data.agent as string | undefined;
      const bonus = (data.bonus_xp as number) || 0;
      if (!agentName || !bonus) break;
      next.agents = prev.agents.map((a) =>
        a.name === agentName
          ? { ...a, xp: Math.min(a.xp + bonus, a.xp_to_next) }
          : a,
      );
      break;
    }
  }

  return next;
}
