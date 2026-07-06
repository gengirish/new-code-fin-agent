"use client";

import { useEffect, useRef, useState } from "react";

import { getAuthHeaders } from "@/lib/auth";
import { getAnalysisStreamUrl } from "@/lib/api";
import type { RunEvent } from "@/lib/types";

interface UseRunStreamResult {
  events: RunEvent[];
  connected: boolean;
  error: string | null;
}

export function useRunStream(runId: string, enabled = true): UseRunStreamResult {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const eventsRef = useRef<RunEvent[]>([]);

  useEffect(() => {
    if (!enabled || !runId) return;

    const controller = new AbortController();
    eventsRef.current = [];
    setEvents([]);
    setConnected(false);
    setError(null);

    async function consumeStream() {
      try {
        const authHeaders = await getAuthHeaders();
        const res = await fetch(getAnalysisStreamUrl(runId), {
          headers: authHeaders,
          signal: controller.signal,
        });

        if (!res.ok) {
          throw new Error(`Stream failed (${res.status})`);
        }
        if (!res.body) {
          throw new Error("Stream body unavailable");
        }

        setConnected(true);
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const parts = buffer.split("\n\n");
          buffer = parts.pop() ?? "";

          for (const part of parts) {
            for (const line of part.split("\n")) {
              if (!line.startsWith("data: ")) continue;
              try {
                const event = JSON.parse(line.slice(6)) as RunEvent;
                event.receivedAt = new Date().toISOString();
                eventsRef.current = [...eventsRef.current, event];
                setEvents(eventsRef.current);
              } catch {
                /* skip malformed SSE chunks */
              }
            }
          }
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : "Stream disconnected");
      } finally {
        setConnected(false);
      }
    }

    void consumeStream();
    return () => controller.abort();
  }, [runId, enabled]);

  return { events, connected, error };
}
