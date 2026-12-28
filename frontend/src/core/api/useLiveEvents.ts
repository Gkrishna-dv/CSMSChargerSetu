import { useEffect, useRef, useState } from 'react';
import { dataMode, openDashboardSocket } from './client';

export type LiveEvent = {
  type: string;
  at?: string;
  chargerId?: string;
  connectorNo?: number;
  messageId?: string;
  action?: string;
  direction?: string;
  frameType?: string;
  status?: string;
  errorCode?: string;
  errorDescription?: string;
  level?: string;
  payload?: unknown;
  response?: unknown;
  durationMs?: number;
  session?: Record<string, unknown>;
  [key: string]: unknown;
};

export function useLiveEvents(onEvent: (event: LiveEvent) => void): boolean {
  const [connected, setConnected] = useState(false);
  const handlerRef = useRef(onEvent);
  handlerRef.current = onEvent;

  useEffect(() => {
    if (dataMode === 'mock') return;
    let active = true;
    let socket: WebSocket | null = null;
    let retryTimer: number | undefined;
    let retryMs = 1500;

    const connect = async () => {
      if (!active) return;
      const ws = await openDashboardSocket(
        (raw) => {
          if (raw && typeof raw === 'object' && 'type' in raw) {
            handlerRef.current(raw as LiveEvent);
          }
        },
        (up) => {
          if (!active) return;
          setConnected(up);
          if (up) {
            retryMs = 1500;
          } else {
            window.clearTimeout(retryTimer);
            retryTimer = window.setTimeout(() => { void connect(); }, retryMs);
            retryMs = Math.min(15000, Math.round(retryMs * 1.6));
          }
        },
      );
      if (!active) {
        ws?.close();
        return;
      }
      socket = ws;
      if (!ws) {
        retryTimer = window.setTimeout(() => { void connect(); }, retryMs);
        retryMs = Math.min(15000, Math.round(retryMs * 1.6));
      }
    };

    void connect();
    return () => {
      active = false;
      window.clearTimeout(retryTimer);
      socket?.close();
    };
  }, []);

  return connected;
}
