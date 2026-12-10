"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSwarm } from "@/hooks/useSwarm";
import { useAuth } from "@/hooks/useAuth";
import { useKeyNav } from "@/hooks/useKeyNav";
import { useMocapBindings } from "@/hooks/mocap/useMocapBindings";
import Header from "@/components/Header";
import Stage from "@/components/Stage";
import TaskPanel from "@/components/TaskPanel";
import FileTree from "@/components/FileTree";
import EventLog from "@/components/EventLog";
import BossOverlay from "@/components/BossOverlay";
import EndScreen from "@/components/EndScreen";
import IdleScreen from "@/components/IdleScreen";
import ResumableRuns from "@/components/ResumableRuns";
import AuthModal from "@/components/AuthModal";
import ModelSettingsModal from "@/components/ModelSettingsModal";
import ToastContainer from "@/components/Toast";
import AgentModal from "@/components/AgentModal";
import { useGeneratedGestures } from "@/hooks/mocap/useGeneratedGestures";
import RelationshipWeb from "@/components/RelationshipWeb";
import ChatInput from "@/components/ChatInput";
import ChatPanel from "@/components/ChatPanel";
import Starfield from "@/components/Starfield";
import Minimap from "@/components/Minimap";
import VTuberStage from "@/components/vtuber/VTuberStage";
import { vrmFileForAgent } from "@/components/vtuber/vrmCredits";
import KeyboardHelpModal from "@/components/KeyboardHelpModal";
import ReviewQueue from "@/components/ReviewQueue";
import ExecutionTimeline from "@/components/ExecutionTimeline";
import AchievementsTicker, {
  type TickerEntry,
} from "@/components/AchievementsTicker";
import LiveQuestPanel from "@/components/LiveQuestPanel";
import ShareButton from "@/components/ShareButton";
import {
  fetchRecentAchievements,
  type RecentAchievement,
} from "@/lib/achievements";
import type { QuestEvent } from "@/lib/quests";
import type { AgentData, AgentEmote } from "@/lib/types";

// How long a manual-trigger override holds before the agent falls
// back to the normal state/mood/emote binding chain. Kept at 5s
// deliberately — short enough that the "fire and return" intent
// reads cleanly, long enough that a recorded gesture completes.
const MANUAL_OVERRIDE_TTL_MS = 5_000;

// ── Top-level gate ─────────────────────────────────────────────────────
// The backend expects a logged-in user for everything meaningful, so the
// page is gated on the cookie session from `useAuth` before the swarm
// dashboard ever mounts. The dashboard component itself is unchanged —
// it still runs `useSwarm` and owns WebSocket lifecycle as before.

export default function Home() {
  const { user, loading, logout } = useAuth();

  // Initial hydrate — show a tiny spinner instead of flashing the login
  // modal while /api/auth/me is in flight.
  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#0a0a12] font-mono text-sm text-white/40">
        loading...
      </div>
    );
  }

  if (!user) {
    return (
      <div className="h-screen w-screen bg-[#0a0a12]">
        <AuthModal />
      </div>
    );
  }

  return <Dashboard />;
}

// Fixed top-right chip showing the current user + quick actions. Rendered
// inside <Dashboard> so the ⚙ button can reach the swarm's `authenticate`
// callback without threading it through context.
function UserChip({
  username,
  isAdmin,
  onLogout,
  onOpenSettings,
}: {
  username: string;
  isAdmin: boolean;
  onLogout: () => void;
  onOpenSettings?: () => void;
}) {
  return (
    <div
      className="fixed top-2 right-24 z-40 flex items-center gap-2 rounded-full border border-white/10 bg-slate-950/80 px-3 py-1 font-mono text-[10px] text-white/70 backdrop-blur-sm"
      style={{ boxShadow: "0 0 12px rgba(139,92,246,0.08)" }}
    >
      <span>
        👤 {username}
        {isAdmin && " 👑"}
      </span>
      {onOpenSettings && (
        <>
          <span className="text-white/20">|</span>
          <button
            type="button"
            onClick={onOpenSettings}
            className="text-cyan-300/70 hover:text-cyan-200 transition-colors"
            title="모델 설정"
            aria-label="모델 설정"
          >
            ⚙ 모델
          </button>
        </>
      )}
      <span className="text-white/20">|</span>
      <a
        href="/mocap"
        className="text-fuchsia-300/70 hover:text-fuchsia-200 transition-colors underline underline-offset-2"
        title="모션 캡처"
      >
        mocap
      </a>
      <span className="text-white/20">|</span>
      <a
        href="/voice"
        className="text-cyan-300/70 hover:text-cyan-200 transition-colors underline underline-offset-2"
        title="음성 프로파일"
      >
        voice
      </a>
      <span className="text-white/20">|</span>
      <a
        href="/podcast"
        className="text-emerald-300/70 hover:text-emerald-200 transition-colors underline underline-offset-2"
        title="멀티캐릭터 팟캐스트"
      >
        podcast
      </a>
      {isAdmin && (
        <>
          <span className="text-white/20">|</span>
          <a
            href="/admin/users"
            className="text-amber-300/70 hover:text-amber-200 transition-colors underline underline-offset-2"
          >
            users
          </a>
          <span className="text-white/20">|</span>
          <a
            href="/admin/memory"
            className="text-amber-300/70 hover:text-amber-200 transition-colors underline underline-offset-2"
          >
            memory
          </a>
          <span className="text-white/20">|</span>
          <a
            href="/admin/runs"
            className="text-amber-300/70 hover:text-amber-200 transition-colors underline underline-offset-2"
          >
            runs
          </a>
        </>
      )}
      <span className="text-white/20">|</span>
      <button
        type="button"
        onClick={onLogout}
        className="text-white/50 hover:text-fuchsia-300 transition-colors underline underline-offset-2"
      >
        logout
      </button>
    </div>
  );
}

function Dashboard() {
  const {
    state, connected, connectionFailed, toasts, dismissToast,
    sendMessage, sendToAgent, startSwarm, resumeRun, resetSwarm, collectCookie,
    authState, authenticate, logout, sessionId,
    emotes, getMouthAmplitude,
    room, chat, sendChat, setDisplayName, joinRoom,
    speakingAgents,
    audioBlocked, unlockAudio,
    chatMood,
    lastRunFieldPaths,
    sandboxMetrics,
    checkpoints,
    resumeFromCheckpoint,
    mocapBindingsRefreshToken,
    mocapBindingEvent,
    mocapTriggerFiredEvent,
  } = useSwarm();
  // Global mocap clip bindings (vrm_file × trigger → clip). Refreshes
  // fully on mount + WS reconnect via ``mocapBindingsRefreshToken``;
  // routine peer edits are applied row-wise via ``mocapBindingEvent``.
  const { lookup: mocapLookup, error: mocapBindingsError } = useMocapBindings(
    mocapBindingsRefreshToken,
    mocapBindingEvent,
  );
  useEffect(() => {
    if (mocapBindingsError) {
      console.warn("[mocap] bindings fetch failed:", mocapBindingsError);
    }
  }, [mocapBindingsError]);
  // Ephemeral "admin fired a manual trigger" override map. Key is the
  // vrm_file so every agent rendered with that model gets the
  // one-shot clip. Fixed 5s TTL — clips cap at 60s server-side but
  // manual triggers are meant for short "fire and return" gestures
  // anyway, so we keep the cutover snappy. We store this in a ref
  // (not state) because the priority check in ``mocapClipIdFor`` runs
  // on every render already via the state/mood/emote tick; bumping a
  // re-render on every fire would be redundant. We do bump a counter
  // state so the memoized callback identity changes and viewers see
  // the new override immediately.
  const manualOverridesRef = useRef<
    Map<string, { clipId: string; expiresAt: number }>
  >(new Map());
  const [manualOverrideBump, setManualOverrideBump] = useState(0);
  const lastFiredSeqRef = useRef(0);
  useEffect(() => {
    if (!mocapTriggerFiredEvent) return;
    if (mocapTriggerFiredEvent.seq <= lastFiredSeqRef.current) return;
    lastFiredSeqRef.current = mocapTriggerFiredEvent.seq;
    manualOverridesRef.current.set(mocapTriggerFiredEvent.vrm_file, {
      clipId: mocapTriggerFiredEvent.clip_id,
      expiresAt: Date.now() + MANUAL_OVERRIDE_TTL_MS,
    });
    // The bump only exists to re-run ``mocapClipIdFor``; defer it one
    // microtask so it isn't a synchronous setState in the effect body
    // (still lands before the next paint).
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) setManualOverrideBump((n) => n + 1);
    });
    return () => {
      cancelled = true;
    };
  }, [mocapTriggerFiredEvent]);
  // Sweep expired overrides every minute so the map doesn't grow
  // unbounded across a long session. An override that's already past
  // its expiry is a no-op in ``mocapClipIdFor`` even before the
  // sweeper gets to it — the sweeper just reclaims the map slot.
  useEffect(() => {
    const t = setInterval(() => {
      const now = Date.now();
      let changed = false;
      for (const [vrm, entry] of manualOverridesRef.current) {
        if (entry.expiresAt <= now) {
          manualOverridesRef.current.delete(vrm);
          changed = true;
        }
      }
      if (changed) setManualOverrideBump((n) => n + 1);
    }, 60_000);
    return () => clearInterval(t);
  }, []);
  // Self-authored signature moves — per agent name, resolved ahead of the
  // per-VRM bindings so a character's own move beats the shared one.
  const agentNamesForGestures = useMemo(
    () => state.agents.map((a) => a.name),
    [state.agents],
  );
  const lastSwarmEvent = state.events.length
    ? state.events[state.events.length - 1]
    : null;
  const generatedGestures = useGeneratedGestures(agentNamesForGestures, lastSwarmEvent);
  // Preview override (▶ in the agent modal): plays a specific clip ref on
  // one agent for the clip's duration, same TTL discipline as the manual
  // trigger map above.
  const previewOverridesRef = useRef<Map<string, { clipRef: string; expiresAt: number }>>(
    new Map(),
  );
  // Spotlight pin from a pixel-sprite click or a gesture preview.
  const [vtPinned, setVtPinned] = useState<string | null>(null);
  const previewGesture = useCallback((agentName: string, clipRef: string, durationS: number) => {
    // Floor of a few seconds: pinning a new agent loads its VRM first,
    // and a 1 s clip whose override had already expired by then was
    // never fetched (the state gesture won instead).
    previewOverridesRef.current.set(agentName, {
      clipRef,
      expiresAt: Date.now() + Math.max(5000, durationS * 1000 + 400),
    });
    // Only the spotlit VRM plays mocap clips, so a preview for anyone
    // else would silently do nothing — bring that agent on stage.
    setVtPinned(agentName);
    setManualOverrideBump((n) => n + 1);
  }, []);
  const mocapClipIdFor = useCallback(
    (agent: AgentData, emote: AgentEmote | null): string | null => {
      const vrmFile = vrmFileForAgent(agent.name);
      const preview = previewOverridesRef.current.get(agent.name);
      if (preview && preview.expiresAt > Date.now()) {
        return preview.clipRef;
      }
      // Manual override wins over every other trigger — admins fire
      // these knowing they want the gesture to interrupt whatever was
      // playing. TTL-guarded so a fire auto-returns to the normal
      // chain after a few seconds.
      const override = manualOverridesRef.current.get(vrmFile);
      if (override && override.expiresAt > Date.now()) {
        return override.clipId;
      }
      // Priority mirrors the procedural gesture stack (ambient → mood →
      // talking → emote → state, highest wins):
      //   1. non-idle state  — active work/talk/celebrate
      //   2. live emote      — momentary reaction (only if not expired)
      //   3. mood            — always-on baseline
      // Picking anything else would leave the procedural system driving
      // one pose layer while mocap drives a conflicting one.
      const st = agent.state;
      if (st && st !== "idle") {
        const own = generatedGestures.lookup(agent.name, "state", st);
        if (own) return own;
        const hit = mocapLookup({ vrmFile, kind: "state", value: st });
        if (hit) return hit.clip_id;
      }
      if (emote?.icon && emote.expiresAt > Date.now()) {
        const own = generatedGestures.lookup(agent.name, "emote", emote.icon);
        if (own) return own;
        const hit = mocapLookup({ vrmFile, kind: "emote", value: emote.icon });
        if (hit) return hit.clip_id;
      }
      if (agent.mood) {
        const own = generatedGestures.lookup(agent.name, "mood", agent.mood);
        if (own) return own;
        const hit = mocapLookup({ vrmFile, kind: "mood", value: agent.mood });
        if (hit) return hit.clip_id;
      }
      // Reference ``manualOverrideBump`` so the callback identity flips
      // when a new manual override lands — forces VTuberStage to
      // re-query with the updated ref. Pure memo-bust; no runtime
      // behavior depends on the counter value.
      void manualOverrideBump;
      return null;
    },
    [mocapLookup, manualOverrideBump, generatedGestures],
  );
  const { user, logout: httpLogout } = useAuth();
  const [selectedAgent, setSelectedAgent] = useState<AgentData | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // Pixel → VTuber transition state
  const [bloomingAgent, setBloomingAgent] = useState<string | null>(null);

  const [shareCopied, setShareCopied] = useState(false);

  const handleShare = useCallback(() => {
    const url = room.code
      ? `${window.location.origin}${window.location.pathname}?room=${room.code}`
      : window.location.href;
    void navigator.clipboard.writeText(url).then(() => {
      setShareCopied(true);
      setTimeout(() => setShareCopied(false), 2000);
    });
  }, [room.code]);

  // A viewer is in spectator mode when they joined via a shared URL (not owner)
  const isSpectator = !room.isOwner;

  // ── Achievements ticker ─────────────────────────────────────────────
  // Initial list comes from the REST endpoint; live additions are
  // forwarded from the swarm event stream below. ``liveAchievement``
  // is a single slot — the ticker appends each new reference into its
  // own internal queue, so we just need to hand it the *latest* match.
  const [tickerRecent, setTickerRecent] = useState<TickerEntry[]>([]);
  const [liveAchievement, setLiveAchievement] = useState<TickerEntry | null>(null);
  useEffect(() => {
    let cancelled = false;
    void fetchRecentAchievements(20)
      .then((rows: RecentAchievement[]) => {
        if (cancelled) return;
        setTickerRecent(
          rows.map((r) => ({
            achievement_id: r.achievement_id,
            title: r.title,
            tier: r.tier,
            character_name: r.character_name,
            species_emoji: r.species_emoji,
            earned_at: r.earned_at,
          })),
        );
      })
      .catch(() => {
        // Empty ticker is the desired fallback when the REST call
        // fails (e.g. backend not yet up). Live events will start
        // populating it as the WS stream comes online.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // ── Live event subscription ─────────────────────────────────────────
  // ``useSwarm`` doesn't expose its raw WebSocket, but every event the
  // socket receives is appended to ``state.events``. Watch the tail of
  // that list for the events we care about and forward the latest
  // matching event into the per-feature ``live*`` state slot. The
  // ticker component dedupes by reference identity, so emitting a new
  // object only when we actually see a new event keeps it from re-
  // pushing the same row on every unrelated dashboard re-render.
  //
  // ``react-hooks/set-state-in-effect`` is suppressed below because
  // this is the canonical "subscribe to an external system" case
  // (the WS-driven event stream that lives inside useSwarm) — exactly
  // what the rule's documentation calls out as a legitimate use of
  // setState within an effect.
  const lastSeenEventIdRef = useRef<number>(-1);
  const [liveQuestEvent, setLiveQuestEvent] = useState<QuestEvent | null>(null);
  useEffect(() => {
    if (state.events.length === 0) return;
    // Walk only events newer than the last one we processed so every
    // event is observed exactly once even if the events array is
    // rebuilt (it's sliced to a 200-event ring buffer in useSwarm).
    let highest = lastSeenEventIdRef.current;
    let nextLiveAchievement: TickerEntry | null = null;
    let nextLiveQuestEvent: QuestEvent | null = null;
    for (const entry of state.events) {
      if (entry.id <= lastSeenEventIdRef.current) continue;
      if (entry.id > highest) highest = entry.id;

      // ``achievement.earned`` carries agent + title. The handler used to
      // wait for ``character.achievement_earned``, which is a server-side
      // persistence event (uuid + id only) and is not sent to browsers.
      if (entry.event === "achievement.earned") {
        const d = entry.data;
        const characterName =
          (d.character_name as string | undefined) ??
          (d.agent as string | undefined) ??
          "";
        const title = (d.title as string | undefined) ?? "";
        const achievementId =
          (d.achievement_id as string | undefined) ?? title;
        if (!characterName || !title) continue;
        nextLiveAchievement = {
          achievement_id: achievementId,
          title,
          tier: ((d.tier as string | undefined) ?? "bronze") as
            | "bronze"
            | "silver"
            | "gold"
            | string,
          character_name: characterName,
          species_emoji: d.species_emoji as string | undefined,
          earned_at:
            (d.earned_at as string | undefined) ??
            new Date(entry.timestamp).toISOString(),
          isLive: true,
        };
      } else if (
        entry.event === "quest.proposed" ||
        entry.event === "quest.activated" ||
        entry.event === "quest.completed"
      ) {
        // Re-shape the wire payload to match the QuestEvent union the
        // panel consumes. We forward the data as-is; the panel only
        // reads it to know "something quest-shaped happened" and
        // refresh its REST cache.
        const d = entry.data;
        if (entry.event === "quest.proposed") {
          const questId = d.quest_id as number | undefined;
          const sessionIdValue = d.session_id as number | undefined;
          const text = d.text as string | undefined;
          if (questId == null || sessionIdValue == null || text == null) continue;
          nextLiveQuestEvent = {
            type: "quest.proposed",
            data: {
              quest_id: questId,
              session_id: sessionIdValue,
              text,
              votes: d.votes as number | undefined,
              status: d.status as
                | "proposed"
                | "active"
                | "completed"
                | "rejected"
                | undefined,
              created_at: d.created_at as string | undefined,
            },
          };
        } else if (entry.event === "quest.activated") {
          const questId = d.quest_id as number | undefined;
          if (questId == null) continue;
          nextLiveQuestEvent = {
            type: "quest.activated",
            data: {
              quest_id: questId,
              session_id: d.session_id as number | undefined,
              activated_round: d.activated_round as number | undefined,
            },
          };
        } else {
          const questId = d.quest_id as number | undefined;
          if (questId == null) continue;
          nextLiveQuestEvent = {
            type: "quest.completed",
            data: {
              quest_id: questId,
              session_id: d.session_id as number | undefined,
              completed_round: d.completed_round as number | undefined,
            },
          };
        }
      }
      // Note: ``betting.market_resolved`` and ``live_share.visibility_changed``
      // are forwarded inside ``/watch/[code]/page.tsx`` (where the
      // betting widget is mounted) and consumed by ``/live`` and
      // ``/admin/ab-compare`` via their own polling fallbacks. Adding
      // dashboard-side fan-out here would create dead state slots.
    }
    if (highest > lastSeenEventIdRef.current) {
      lastSeenEventIdRef.current = highest;
    }
    // Single setState per effect run (only when a relevant event landed).
    // Multiple matches in one batch collapse to the last one — the
    // ticker queue + quest panel are both event-driven, so the latest
    // wins is the right call (the panel polls /api/quests on top of
    // this for full history, and the ticker keeps a queue internally).
    if (nextLiveAchievement) {
      setLiveAchievement(nextLiveAchievement);
    }
    if (nextLiveQuestEvent) {
      setLiveQuestEvent(nextLiveQuestEvent);
    }
  }, [state.events]);

  // Panel visibility — toggled by keyboard shortcuts
  const [showTasks, setShowTasks] = useState(true);
  const [showFiles, setShowFiles] = useState(true);
  const [showChat, setShowChat] = useState(true);

  const { showHelp, setShowHelp } = useKeyNav({
    onToggleTasks: () => setShowTasks((v) => !v),
    onToggleFiles: () => setShowFiles((v) => !v),
    onToggleChat: () => setShowChat((v) => !v),
    isRunning: state.status === "running",
  });

  const needsAuth = authState.status !== "authenticated";

  // If auth is lost while the settings modal is open, drop the open
  // state so the modal doesn't silently re-appear once the user
  // re-authenticates through AuthModal. Derived during render from the
  // auth transition (prev-value pattern) instead of an effect.
  const [prevNeedsAuth, setPrevNeedsAuth] = useState(needsAuth);
  if (needsAuth !== prevNeedsAuth) {
    setPrevNeedsAuth(needsAuth);
    if (needsAuth && settingsOpen) setSettingsOpen(false);
  }

  // Floating user chrome (chip + settings modal). Rendered inside every
  // Dashboard layout variant so the ⚙ action is reachable from idle,
  // running, and finished states alike.
  //
  // Mutual exclusion: AuthModal and ModelSettingsModal both solicit model
  // credentials, so showing them simultaneously would stack two overlays
  // on top of each other. When ``needsAuth`` is true the AuthModal owns
  // that UX — suppress the settings modal (and ignore ⚙ clicks) until
  // the user is authenticated.
  const userChrome = user ? (
    <>
      <UserChip
        username={user.username}
        isAdmin={user.role === "admin"}
        onLogout={() => void httpLogout()}
        onOpenSettings={() => {
          if (!needsAuth) setSettingsOpen(true);
        }}
      />
      {settingsOpen && !needsAuth && (
        <ModelSettingsModal
          authState={authState}
          onAuthenticate={authenticate}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </>
  ) : null;

  const handleSelectAgent = useCallback(
    (name: string) => {
      const agent = state.agents.find((a) => a.name === name);
      if (agent) setSelectedAgent(agent);
    },
    [state.agents],
  );

  // Clicking a pixel sprite → bloom dissolve → VTuber reveal
  const handlePixelClick = useCallback(
    (name: string) => {
      if (bloomingAgent) return; // already transitioning
      setBloomingAgent(name);
      const t = setTimeout(() => {
        setVtPinned(name);
        setBloomingAgent(null);
      }, 520);
      return () => clearTimeout(t);
    },
    [bloomingAgent],
  );

  // ── Idle ────────────────────────────────────────────────────────────
  if (state.status === "idle") {
    return (
      <div className="flex h-screen flex-col relative">
        <Starfield intensity={0.3} />
        <Header
          projectName=""
          round={0}
          maxRounds={0}
          sky=""
          connected={connected}
          isAdmin={user?.role === "admin"}
        />
        <main className="flex-1 relative z-10">
          <IdleScreen
            connected={connected && !needsAuth}
            onStart={startSwarm}
            lastRunFieldPaths={lastRunFieldPaths}
          />
          {/* Pinned to the bottom so the idle layout does not move when
              the list is empty (it renders nothing then). */}
          <div className="absolute inset-x-0 bottom-6 flex justify-center">
            <ResumableRuns enabled={connected && !needsAuth} onResume={resumeRun} />
          </div>
        </main>
        <ToastContainer toasts={toasts} onDismiss={dismissToast} />
        {needsAuth && authState.status !== "unknown" && (
          <AuthModal authState={authState} onAuthenticate={authenticate} />
        )}
        {userChrome}
      </div>
    );
  }

  // ── Finished ────────────────────────────────────────────────────────
  if (state.status === "finished") {
    return (
      <div className="flex h-screen flex-col relative">
        <Starfield intensity={0.8} sky="night" />
        <Header
          projectName={state.project_name}
          round={state.round}
          maxRounds={state.max_rounds}
          sky={state.sky}
          connected={connected}
          isAdmin={user?.role === "admin"}
        />
        <main className="flex-1 overflow-hidden relative z-10">
          <EndScreen
            finalAnswer={state.final_answer}
            epilogue={state.epilogue}
            leaderboard={state.leaderboard}
            multiverse={state.multiverse}
            graveyard={state.graveyard}
            files={state.files}
            projectName={state.project_name}
            sessionId={sessionId}
            completed={state.completed}
            incompleteReason={state.incompleteReason}
            checkpoints={checkpoints}
            onReset={resetSwarm}
            onResumeFromCheckpoint={resumeFromCheckpoint}
          />
        </main>
        <ToastContainer toasts={toasts} onDismiss={dismissToast} />
        {needsAuth && authState.status !== "unknown" && (
          <AuthModal authState={authState} onAuthenticate={authenticate} />
        )}
        {userChrome}
      </div>
    );
  }

  // ── Running — full dashboard ─────────────────────────────────────────
  return (
    <div className="flex h-screen flex-col relative overflow-hidden">
      <Starfield intensity={state.boss ? 0.9 : 0.5} sky={state.sky} />

      {connectionFailed && (
        <div className="relative z-50 w-full bg-red-900/90 border-b border-red-500/50 px-4 py-2 text-center font-mono text-xs text-red-200">
          Connection lost — please refresh
        </div>
      )}

      {isSpectator && (
        <div className="fixed top-2 left-2 z-50 flex items-center gap-1.5 rounded-full border border-cyan-500/30 bg-cyan-950/80 px-3 py-1 font-mono text-[10px] text-cyan-300 backdrop-blur-sm">
          <span className="inline-block w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse" />
          Spectator
          {room.viewerCount > 1 && (
            <span className="text-cyan-400/60 ml-1">{room.viewerCount} viewers</span>
          )}
        </div>
      )}

      <Header
        projectName={state.project_name}
        round={state.round}
        maxRounds={state.max_rounds}
        sky={state.sky}
        connected={connected}
        isAdmin={user?.role === "admin"}
      />

      <main className="flex flex-1 overflow-hidden relative z-10 gap-0">

        {/* ── Left: VTuber stage ──────────────────────────────────────── */}
        <div
          className="flex shrink-0 flex-col"
          style={{
            width: 356,
            borderRight: "1px solid rgba(139,92,246,0.1)",
            padding: "6px",
          }}
        >
          <VTuberStage
            agents={state.agents}
            getMouthAmplitude={getMouthAmplitude}
            speakingAgents={speakingAgents}
            onSelectAgent={handleSelectAgent}
            backdrop="studio"
            forcePinnedAgent={vtPinned}
            emotes={emotes}
            mocapClipIdFor={mocapClipIdFor}
            audioBlocked={audioBlocked}
            onUnlockAudio={unlockAudio}
          />
        </div>

        {/* ── Center: pixel map + event log ───────────────────────────── */}
        <div className="flex flex-1 flex-col min-w-0" style={{ padding: "6px", gap: "6px" }}>

          {/* Top-of-stage achievements strip — fed by ``state.events``
              forwarding for ``character.achievement_earned``. The strip
              height stays compact so it doesn't eat into the pixel-map
              area. */}
          <AchievementsTicker recent={tickerRecent} liveEvent={liveAchievement} />

          {/* Pixel map — terminal frame aesthetic */}
          <div
            className="relative flex-[3] min-h-0 rounded-xl overflow-hidden scanlines"
            style={{
              border: "1px solid rgba(139,92,246,0.18)",
              boxShadow: "0 0 0 1px rgba(0,0,0,0.6) inset, 0 0 32px rgba(139,92,246,0.06)",
            }}
          >
            {/* Corner bracket marks — cyber terminal aesthetic */}
            <CornerMarks />

            <Stage
              agents={state.agents}
              sky={state.sky}
              boss={state.boss}
              cookies={state.cookies}
              emotes={emotes}
              getMouthAmplitude={getMouthAmplitude}
              onSelectAgent={handlePixelClick}
              onCookieCollected={collectCookie}
              transitioningAgent={bloomingAgent}
            />
            {state.boss && <BossOverlay boss={state.boss} />}

            <div className="absolute bottom-2 right-2 w-28 z-10">
              <Minimap agents={state.agents} onSelectAgent={handleSelectAgent} />
            </div>
          </div>

          {/* Event log */}
          <div
            className="flex-[1] min-h-0 rounded-xl overflow-hidden"
            style={{ border: "1px solid rgba(255,255,255,0.06)" }}
          >
            <EventLog events={state.events} />
          </div>
        </div>

        {/* ── Right: sidebar panels ────────────────────────────────────── */}
        {/* Panels keep their natural height (``*:shrink-0``) so the column
            scrolls. With the default flex-shrink they were squashed and
            their overflow-hidden boxes painted over each other — at
            1280×800 the Agents list sat under the Files panel and its
            cards could not be clicked. */}
        <div
          className="flex flex-col overflow-y-auto scrollbar-thin *:shrink-0"
          style={{
            width: 308,
            borderLeft: "1px solid rgba(255,255,255,0.05)",
            padding: "6px",
            gap: "6px",
          }}
        >
          {showTasks && <TaskPanel tasks={state.tasks} />}

          <ReviewQueue tasks={state.tasks} currentRound={state.round} />

          <ExecutionTimeline events={state.events} />

          <RelationshipWeb
            agents={state.agents}
            relationships={state.relationships}
            onSelectAgent={handleSelectAgent}
          />

          {/* Live quest designer — viewers propose/upvote quests; admins
              can activate/complete inline. ``sessionId`` may be null on
              a fresh connect (before the auth.status round-trip), so
              suppress the panel until it's known. The panel polls /api/
              quests every 5 s and reconciles via ``liveQuestEvent`` from
              the swarm WS for sub-poll updates. */}
          {sessionId != null && (
            <LiveQuestPanel
              sessionId={sessionId}
              isAdmin={user?.role === "admin"}
              liveQuestEvent={liveQuestEvent}
            />
          )}

          {showChat && (
            <div style={{ height: 272 }}>
              <ChatPanel
                room={room}
                messages={chat}
                onSend={sendChat}
                onSetName={setDisplayName}
                onJoinRoom={joinRoom}
                chatMood={chatMood}
              />
            </div>
          )}

          {showFiles && <FileTree files={state.files} sessionId={sessionId} />}

          {/* Agent Cards */}
          <div
            className="flex flex-col rounded-xl overflow-hidden"
            style={{ border: "1px solid rgba(139,92,246,0.15)" }}
          >
            <div
              className="flex items-center gap-2 px-3 py-2"
              style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}
            >
              <span className="text-violet-400 text-[11px]">◈</span>
              <h3 className="text-[11px] font-bold text-violet-300 font-mono tracking-widest uppercase">
                Agents
              </h3>
              <span
                className="ml-auto font-mono text-[9px] rounded-full px-2 py-0.5"
                style={{
                  background: "rgba(139,92,246,0.15)",
                  color: "#a78bfa",
                  border: "1px solid rgba(139,92,246,0.25)",
                }}
              >
                {state.agents.length}
              </span>
            </div>
            <div
              className="flex flex-col overflow-y-auto scrollbar-thin"
              style={{ maxHeight: 240, gap: "4px", padding: "6px" }}
            >
              {state.agents.map((agent) => (
                <AgentCard
                  key={agent.name}
                  agent={agent}
                  onClick={() => setSelectedAgent(agent)}
                />
              ))}
            </div>
          </div>
        </div>
      </main>

      {/* Chat input — push-to-talk row is hidden while VibeVoice TTS
          is in use, because vibevoice 1.0.0 pins transformers~=4.51
          and Cohere ASR (which powers the mic) requires transformers
          5.x. Re-mount <PushToTalkButton/> here once ASR and TTS can
          share a transformers version again. */}
      <ChatInput onSend={sendMessage} connected={connected} />

      {/* Status bar */}
      <footer
        className="flex items-center justify-between gap-4 pl-4 pr-14 py-1.5 font-mono text-[9px] relative z-10"
        style={{
          borderTop: "1px solid rgba(255,255,255,0.04)",
          background: "rgba(7,6,15,0.9)",
          color: "#534a78",
        }}
      >
        <div className="flex items-center gap-4">
          <span className="text-violet-800">⬡ autonoma</span>
          <span>agents:{state.agents.length}</span>
          <span>files:{state.files.length}</span>
          <span>events:{state.events.length}</span>
          {state.boss && (
            <span style={{ color: "#fb7185" }}>BOSS:{state.boss.name}</span>
          )}
          <span className="text-white/20">|</span>
          <button
            type="button"
            onClick={() => setShowTasks((v) => !v)}
            title="Tasks [T]"
            className={`hover:text-violet-400 transition-colors ${showTasks ? "text-violet-600" : "text-white/30"}`}
          >
            tasks
          </button>
          <button
            type="button"
            onClick={() => setShowChat((v) => !v)}
            title="Chat [C]"
            className={`hover:text-cyan-400 transition-colors ${showChat ? "text-cyan-700" : "text-white/30"}`}
          >
            chat
          </button>
          <button
            type="button"
            onClick={() => setShowFiles((v) => !v)}
            title="Files [F]"
            className={`hover:text-green-400 transition-colors ${showFiles ? "text-green-700" : "text-white/30"}`}
          >
            files
          </button>
          <button
            type="button"
            onClick={() => setShowHelp(true)}
            title="Keyboard shortcuts [?]"
            className="hover:text-white/60 transition-colors text-white/25"
          >
            ?
          </button>
        </div>
        <div className="flex items-center gap-3">
          {sandboxMetrics.runs > 0 && (
            <span className="text-white/35 font-mono" title="Sandbox code runs: total / success / failure / timeout">
              Code runs: {sandboxMetrics.runs} ✓{sandboxMetrics.runs - sandboxMetrics.failures} ✗{sandboxMetrics.failures} ⏱{sandboxMetrics.timeouts}
            </span>
          )}
          {room.code && (
            <span className="text-white/25 font-mono">
              room:{room.code.slice(0, 6)}
              {room.viewerCount > 1 && ` (${room.viewerCount})`}
            </span>
          )}
          <button
            type="button"
            onClick={handleShare}
            className="rounded px-2 py-0.5 text-[9px] font-mono transition-colors"
            style={{
              background: shareCopied ? "rgba(34,197,94,0.15)" : "rgba(139,92,246,0.12)",
              color: shareCopied ? "#86efac" : "#a78bfa",
              border: shareCopied ? "1px solid rgba(34,197,94,0.3)" : "1px solid rgba(139,92,246,0.2)",
            }}
          >
            {shareCopied ? "Copied!" : "Share"}
          </button>
          <ShareButton roomCode={room?.code ?? null} sessionId={sessionId} />
          {authState.status === "authenticated" && (
            <>
              <span>
                {authState.isAdmin ? "admin" : `${authState.provider}/${authState.model}`}
              </span>
              <button
                onClick={logout}
                className="hover:text-violet-400 transition-colors underline underline-offset-2"
              >
                logout
              </button>
            </>
          )}
        </div>
      </footer>

      <ToastContainer toasts={toasts} onDismiss={dismissToast} />

      {selectedAgent && (
        <AgentModal
          agent={selectedAgent}
          onClose={() => setSelectedAgent(null)}
          onSend={sendToAgent}
          relationships={state.relationships}
          gestures={generatedGestures.forAgent(selectedAgent.name)}
          onPreviewGesture={(clipRef, durationS) =>
            previewGesture(selectedAgent.name, clipRef, durationS)
          }
          onVoteGesture={(id, up) => void generatedGestures.vote(id, up)}
          onComposeGesture={(kind, value) =>
            void generatedGestures.generate(selectedAgent.name, kind, value, {
              force: true,
              role: selectedAgent.role,
              mood: selectedAgent.mood,
            })
          }
          onExportGesture={(clipRef) => {
            // The .vrma builder (GLTFExporter + three-vrm-animation) is
            // pulled in on demand so the dashboard route stays lean.
            void import("@/lib/mocap/vrma")
              .then((m) =>
                m.exportClipRefAsVrma(clipRef, `/vrm/${vrmFileForAgent(selectedAgent.name)}`),
              )
              .catch((err: unknown) => console.warn("[gestures] .vrma export failed", err));
          }}
        />
      )}

      {needsAuth && authState.status !== "unknown" && (
        <AuthModal authState={authState} onAuthenticate={authenticate} />
      )}

      {showHelp && <KeyboardHelpModal onClose={() => setShowHelp(false)} />}

      {userChrome}
    </div>
  );
}

// ── Corner bracket marks ──────────────────────────────────────────────
// Decorative corner marks around the pixel-map stage panel.
// Pure CSS, zero runtime cost.
function CornerMarks() {
  const corner =
    "absolute w-3 h-3 pointer-events-none z-10";
  const lineStyle = "absolute bg-violet-500/50";
  return (
    <>
      {/* top-left */}
      <span className={`${corner} top-1.5 left-1.5`}>
        <span className={`${lineStyle} top-0 left-0 h-px w-full`} />
        <span className={`${lineStyle} top-0 left-0 w-px h-full`} />
      </span>
      {/* top-right */}
      <span className={`${corner} top-1.5 right-1.5`}>
        <span className={`${lineStyle} top-0 right-0 h-px w-full`} />
        <span className={`${lineStyle} top-0 right-0 w-px h-full`} />
      </span>
      {/* bottom-left */}
      <span className={`${corner} bottom-1.5 left-1.5`}>
        <span className={`${lineStyle} bottom-0 left-0 h-px w-full`} />
        <span className={`${lineStyle} bottom-0 left-0 w-px h-full`} />
      </span>
      {/* bottom-right */}
      <span className={`${corner} bottom-1.5 right-1.5`}>
        <span className={`${lineStyle} bottom-0 right-0 h-px w-full`} />
        <span className={`${lineStyle} bottom-0 right-0 w-px h-full`} />
      </span>
    </>
  );
}

// ── Agent Card ────────────────────────────────────────────────────────
const MOOD_STYLES: Record<string, { bg: string; color: string }> = {
  happy:      { bg: "rgba(16,185,129,0.15)",  color: "#6ee7b7" },
  excited:    { bg: "rgba(245,158,11,0.15)",  color: "#fcd34d" },
  frustrated: { bg: "rgba(239,68,68,0.15)",   color: "#fca5a5" },
  proud:      { bg: "rgba(139,92,246,0.15)",  color: "#c4b5fd" },
  worried:    { bg: "rgba(249,115,22,0.15)",  color: "#fdba74" },
  relaxed:    { bg: "rgba(34,211,238,0.15)",  color: "#67e8f9" },
  determined: { bg: "rgba(251,191,36,0.15)",  color: "#fde68a" },
  focused:    { bg: "rgba(99,102,241,0.15)",  color: "#a5b4fc" },
};

function AgentCard({ agent, onClick }: { agent: AgentData; onClick: () => void }) {
  const xpPct = agent.xp_to_next > 0 ? (agent.xp / agent.xp_to_next) * 100 : 0;
  const mood = MOOD_STYLES[agent.mood] ?? { bg: "rgba(255,255,255,0.06)", color: "#9d8ec4" };

  return (
    <button
      type="button"
      onClick={onClick}
      className="w-full text-left rounded-lg transition-all"
      style={{
        background: "rgba(17,14,38,0.6)",
        border: "1px solid rgba(255,255,255,0.06)",
        padding: "7px 9px",
      }}
      onMouseEnter={(e) => {
        (e.currentTarget as HTMLButtonElement).style.borderColor = "rgba(139,92,246,0.28)";
      }}
      onMouseLeave={(e) => {
        (e.currentTarget as HTMLButtonElement).style.borderColor = "rgba(255,255,255,0.06)";
      }}
    >
      <div className="flex items-center gap-2">
        <span className="text-base leading-none">{agent.species_emoji || agent.emoji}</span>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-1.5">
            <span
              className="text-[11px] font-bold truncate font-mono"
              style={{ color: "#ede9fe" }}
            >
              {agent.name}
            </span>
            <span className="text-[9px] font-mono" style={{ color: "#f59e0b" }}>
              L{agent.level}
            </span>
          </div>
          <div className="flex items-center gap-1.5 mt-0.5">
            <span className="text-[9px] font-mono" style={{ color: "#534a78" }}>
              {agent.role}
            </span>
            {agent.rarity && agent.rarity !== "common" && (
              <span
                className="text-[8px] rounded px-1 font-mono"
                style={{
                  background:
                    agent.rarity === "legendary"
                      ? "rgba(245,158,11,0.15)"
                      : agent.rarity === "rare"
                        ? "rgba(139,92,246,0.15)"
                        : "rgba(34,211,238,0.15)",
                  color:
                    agent.rarity === "legendary"
                      ? "#fcd34d"
                      : agent.rarity === "rare"
                        ? "#c4b5fd"
                        : "#67e8f9",
                }}
              >
                {agent.rarity}
              </span>
            )}
          </div>
        </div>
        <span
          className="rounded-full px-1.5 py-0.5 text-[8px] font-mono shrink-0"
          style={{ background: mood.bg, color: mood.color }}
        >
          {agent.mood}
        </span>
      </div>

      {/* XP bar */}
      <div className="mt-2 flex items-center gap-1.5">
        <div
          className="h-0.5 flex-1 rounded-full overflow-hidden"
          style={{ background: "rgba(255,255,255,0.07)" }}
        >
          <div
            className="h-full rounded-full transition-all duration-500"
            style={{
              width: `${xpPct}%`,
              background: "linear-gradient(90deg, #7c3aed, #22d3ee)",
            }}
          />
        </div>
        <span className="text-[8px] font-mono" style={{ color: "#534a78" }}>
          {agent.xp}/{agent.xp_to_next}
        </span>
      </div>

      {/* Traits */}
      {agent.traits && agent.traits.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {agent.traits.slice(0, 3).map((t) => (
            <span
              key={t}
              className="rounded px-1 py-0.5 text-[7px] font-mono"
              style={{ background: "rgba(139,92,246,0.08)", color: "#534a78" }}
            >
              {t}
            </span>
          ))}
        </div>
      )}
    </button>
  );
}
