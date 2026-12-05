import { useEffect, useRef } from "react";
import { authedFetch, httpBase } from "../../api";
import { type EmotionName } from "./EmotionState";

/** 桌宠是否正处于一轮对话中（由 App.tsx 在 turn_start/turn_done 时维护）。
 * 对话进行中主动心跳不抢状态、也不浪费 LLM 调用。 */
declare global {
  interface Window {
    __deskmateTurnActive?: boolean;
  }
}

/** 等本轮对话结束后再补送：每 1.5s 查一次，最多等 30s。 */
const TURN_WAIT_MS = 1_500;
const TURN_WAIT_MAX_ATTEMPTS = 20;

/** 本轮一直不来就放弃并留日志，不无限排队（也不会把旧负载送到下一次对话里）。 */
function whenIdle(run: () => void, attempt = 0) {
  if (!window.__deskmateTurnActive) {
    run();
    return;
  }
  if (attempt >= TURN_WAIT_MAX_ATTEMPTS) {
    console.warn("[DeskMate] 主动负载等待本轮对话超时，已放弃");
    return;
  }
  setTimeout(() => whenIdle(run, attempt + 1), TURN_WAIT_MS);
}

type TickData = {
  action?: string;
  confidence?: number;
  reason?: string;
  reasoning?: string;
  user_activity?: string;
  suggestion_content?: string;
  suggestion_type?: string;
  companion_message?: string;
  what_user_doing?: string;
  interview?: {
    session_id?: string;
    questions?: unknown[];
    total?: number;
    note?: string;
    layer?: string;
  };
  validation?: { id?: string; scenario?: unknown };
  [key: string]: unknown;
};

/** 状态类更新：只在空闲时推送，避免覆盖真实对话状态。 */
function emitStatus(data: TickData) {
  let emotion: EmotionName = "thinking";
  let activityText = data.suggestion_content || data.reason || "待机中";
  if (data.action === "no_action") {
    if (data.user_activity === "active") {
      emotion = "focused";
      activityText = "专注陪伴中";
    } else if (data.user_activity === "busy") {
      emotion = "concerned";
      activityText = data.reason || "忙碌中（会议 / 通话）";
    } else {
      emotion = "idle";
      activityText = "离开电脑";
    }
  } else if (data.action === "suggest") {
    emotion = "concerned";
  }

  window.dispatchEvent(
    new CustomEvent("deskmate:status", {
      detail: {
        activity: activityText,
        emotion,
        confidence: data.confidence,
      },
    }),
  );
}

/** 带负载的事件：已经花过 LLM 的钱、且有冷却，不能因为「刚好在对话」整包丢掉。 */
function emitPayload(data: TickData) {
  const iv = data.interview;
  if (iv?.session_id && Array.isArray(iv.questions) && iv.questions.length) {
    window.dispatchEvent(
      new CustomEvent("deskmate:interview", {
        detail: {
          session_id: iv.session_id,
          questions: iv.questions,
          total: iv.total ?? iv.questions.length,
          note: iv.note,
          layer: iv.layer ?? "cognitive",
        },
      }),
    );
  }

  if (data.validation?.id && data.validation?.scenario) {
    window.dispatchEvent(
      new CustomEvent("deskmate:validation", {
        detail: { scenario: data.validation },
      }),
    );
  }

  if (data.action === "suggest" && data.suggestion_content) {
    window.dispatchEvent(
      new CustomEvent("deskmate:suggestion", {
        detail: {
          id: `tick-${Date.now()}`,
          suggestion_content: data.suggestion_content,
          suggestion_type: data.suggestion_type || "generic",
          confidence: data.confidence,
          reasoning: data.reasoning,
        },
      }),
    );
  }

  if (data.companion_message) {
    window.dispatchEvent(
      new CustomEvent("deskmate:companion", {
        detail: {
          id: `companion-${Date.now()}`,
          text: data.companion_message,
          type: "companion",
        },
      }),
    );
  }

  if (data.what_user_doing) {
    window.dispatchEvent(
      new CustomEvent("deskmate:activity-desc", {
        detail: { text: data.what_user_doing },
      }),
    );
  }
}

/**
 * 主动感知 TICK —— 「桌面活动触发」而非盲心跳。
 *
 * - 在 deskmate 模式且主动模式开启时运行；对话进行中跳过。
 * - 用户回到窗口 / 与界面交互（focus / 可见 / mousemove / keydown）时去抖触发（≥15s 一次），
 *   对应「感知到桌面活动变化才跑推理，平时不打扰」。
 * - 保留一个 5 分钟慢心跳兜底，保证长时间无交互时仍有生命感。
 *
 * 对话边界：tick 发出去之后才开始的那一轮，不该让这一包成果作废。状态类更新让开
 * （避免覆盖真实对话状态），但访谈 / 验证 / 建议这类付费且带冷却的负载排队到本轮
 * 结束后补送 —— 旧行为是直接 return，整包丢掉，用户看不到、后端以为已送达。
 */
export function useProactiveTick({
  agent,
  enabled = true,
}: {
  agent: string;
  enabled?: boolean;
}) {
  const heartbeatRef = useRef<ReturnType<typeof setTimeout>>();

  useEffect(() => {
    if (agent !== "deskmate" || !enabled) return;

    let lastTick = 0;
    const MIN_GAP = 15_000; // 15s（原 45s 太长，用户离开再回来要等很久才感知到状态变化）
    // 慢心跳兜底间隔：默认 5 分钟；后端 tick 返回 heartbeat_interval_ms 时用活力调制值覆盖
    // （活力低 → 间隔拉长 → 累了不打扰）。
    const heartbeatMsRef = { current: 5 * 60_000 };

    const tick = async () => {
      // 对话进行中：不动状态、不烧 LLM，等本轮结束再说
      if (window.__deskmateTurnActive) return;
      try {
        const res = await authedFetch(`${httpBase()}/v1/deskmate/proactive/tick`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        if (!res.ok) return;
        const data = (await res.json()) as TickData | null;
        if (!data) return;

        // 活力调制的心跳间隔：后端已按活力折算好，前端据此重新调度慢心跳
        if (
          typeof data.heartbeat_interval_ms === "number" &&
          data.heartbeat_interval_ms >= 5_000
        ) {
          heartbeatMsRef.current = data.heartbeat_interval_ms;
        }

        // 请求发出后才进入的一轮：状态让开，负载排队补送（不丢包）
        if (window.__deskmateTurnActive) {
          whenIdle(() => emitPayload(data));
          return;
        }

        emitStatus(data);
        emitPayload(data);
      } catch (err) {
        console.error("[DeskMate] tick error:", err);
      }
    };

    // 桌面活动触发（去抖）
    const maybeTick = () => {
      const now = Date.now();
      if (now - lastTick < MIN_GAP) return;
      if (window.__deskmateTurnActive) return;
      lastTick = now;
      void tick();
    };

    window.addEventListener("focus", maybeTick);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) maybeTick();
    });
    window.addEventListener("mousemove", maybeTick);
    window.addEventListener("keydown", maybeTick);

    // 慢心跳兜底（仅页面可见时）：自调度 setTimeout，间隔跟随活力调制动态变化
    const scheduleHeartbeat = () => {
      if (heartbeatRef.current) clearTimeout(heartbeatRef.current);
      heartbeatRef.current = setTimeout(() => {
        if (!document.hidden) maybeTick();
        scheduleHeartbeat();
      }, heartbeatMsRef.current);
    };
    scheduleHeartbeat();

    // 首屏延迟 8 秒先跑一次
    const firstTimer = setTimeout(maybeTick, 8_000);

    return () => {
      clearTimeout(firstTimer);
      if (heartbeatRef.current) clearTimeout(heartbeatRef.current);
      window.removeEventListener("focus", maybeTick);
      document.removeEventListener("visibilitychange", maybeTick as EventListener);
      window.removeEventListener("mousemove", maybeTick);
      window.removeEventListener("keydown", maybeTick);
    };
  }, [agent, enabled]);
}
