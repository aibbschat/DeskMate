/**
 * useProactiveTick 的对话边界契约：
 * - 状态类更新在对话中必须让开（不覆盖真实对话状态）；
 * - 访谈/验证/建议这类「已付费且有冷却」的负载不能整包丢，排队到本轮结束后补送。
 */

import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useProactiveTick } from "./useProactiveTick";

type Payload = Record<string, unknown>;

function deferredTick() {
  let resolve!: (value: Response) => void;
  const fetchMock = vi.fn(
    () =>
      new Promise<Response>((r) => {
        resolve = r;
      }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return {
    fetchMock,
    resolveWith(payload: Payload) {
      resolve({ ok: true, json: async () => payload } as unknown as Response);
    },
  };
}

/** 渲染 hook 并推进到首屏那次 tick（8s 延迟）。 */
async function mountAndFireFirstTick(fetchMock: ReturnType<typeof vi.fn>) {
  renderHook(() => useProactiveTick({ agent: "deskmate" }));
  await act(async () => {
    vi.advanceTimersByTime(8_000);
  });
  expect(fetchMock).toHaveBeenCalledTimes(1);
}

function listen(names: string[]) {
  const seen: string[] = [];
  const handlers = names.map((name) => {
    const h = () => seen.push(name);
    window.addEventListener(name, h as EventListener);
    return { name, h };
  });
  return {
    seen,
    stop() {
      handlers.forEach(({ name, h }) => window.removeEventListener(name, h as EventListener));
    },
  };
}

const INTERVIEW_PAYLOAD: Payload = {
  action: "no_action",
  user_activity: "active",
  interview: { session_id: "iv_test", questions: [{ id: "q1" }], total: 1 },
};

beforeEach(() => {
  vi.useFakeTimers();
  window.__deskmateTurnActive = false;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.__deskmateTurnActive = false;
});

describe("useProactiveTick · 对话边界", () => {
  it("对话中的 tick 结果：状态让开，访谈负载排队到本轮结束后补送", async () => {
    const tick = deferredTick();
    const bus = listen(["deskmate:status", "deskmate:interview"]);

    await mountAndFireFirstTick(tick.fetchMock);

    // 请求发出之后才进入一轮（这是旧实现整包丢弃的场景）
    window.__deskmateTurnActive = true;
    await act(async () => {
      tick.resolveWith(INTERVIEW_PAYLOAD);
      await Promise.resolve();
    });
    expect(bus.seen).toEqual([]);

    // 本轮结束 → 负载补送，且不补送状态（避免覆盖对话状态）
    window.__deskmateTurnActive = false;
    await act(async () => {
      vi.advanceTimersByTime(1_500);
    });
    expect(bus.seen).toEqual(["deskmate:interview"]);

    bus.stop();
  });

  it("空闲时状态与负载都立即送达", async () => {
    const tick = deferredTick();
    const bus = listen(["deskmate:status", "deskmate:interview"]);

    await mountAndFireFirstTick(tick.fetchMock);
    await act(async () => {
      tick.resolveWith(INTERVIEW_PAYLOAD);
      await Promise.resolve();
    });

    expect(bus.seen).toContain("deskmate:status");
    expect(bus.seen).toContain("deskmate:interview");

    bus.stop();
  });

  it("本轮迟迟不结束时不无限排队，放弃补送", async () => {
    const tick = deferredTick();
    const bus = listen(["deskmate:interview"]);
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

    await mountAndFireFirstTick(tick.fetchMock);
    window.__deskmateTurnActive = true;
    await act(async () => {
      tick.resolveWith(INTERVIEW_PAYLOAD);
      await Promise.resolve();
    });

    // 20 × 1.5s = 30s 之后放弃
    await act(async () => {
      vi.advanceTimersByTime(31_000);
    });
    expect(bus.seen).toEqual([]);
    expect(warn).toHaveBeenCalled();

    warn.mockRestore();
    bus.stop();
  });
});
