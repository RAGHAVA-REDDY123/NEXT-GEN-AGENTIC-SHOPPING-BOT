"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { ChatMessage, ConnectionStatus, ProductItem, ToolChip } from "@/types/chat";
import { getWsBaseUrl } from "@/lib/backendUrl";

function normalizeProduct(raw: any): ProductItem {
  const id = Number(raw?.pid ?? raw?.id ?? 0);
  const title = String(raw?.title ?? raw?.name ?? "Product");
  const stockStatus = String(raw?.stock_status ?? (raw?.in_stock === false ? "out_of_stock" : "in_stock"));
  return {
    id,
    pid: id,
    title,
    name: title,
    sku: raw?.sku,
    slug: raw?.slug,
    brand: raw?.brand,
    category: raw?.category,
    price: Number(raw?.price ?? 0),
    stock_status: stockStatus,
    in_stock: stockStatus !== "out_of_stock",
    rating: typeof raw?.rating === "number" ? raw.rating : parseFloat(String(raw?.rating || "0")) || undefined,
    review_count: raw?.review_count,
    attributes: raw?.attributes && typeof raw.attributes === "object" ? raw.attributes : undefined,
  };
}

export function useShoppingWebSocket() {
  const [status, setStatus] = useState<ConnectionStatus>("connecting");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [liveActivity, setLiveActivity] = useState<string | null>(null);
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null);

  const socketRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const reconnectAttemptsRef = useRef<number>(0);
  const sessionIdRef = useRef<string>("");
  const abortedRef = useRef<boolean>(false);
  const isGeneratingRef = useRef<boolean>(false);
  const activeRequestIdRef = useRef<string | null>(null);
  const activeAssistantIdRef = useRef<string | null>(null);

  useEffect(() => {
    let sid = typeof window !== "undefined" ? sessionStorage.getItem("shoppilot_session_id") : null;
    if (!sid) {
      sid = "sp-" + Math.random().toString(36).substring(2, 10);
      if (typeof window !== "undefined") {
        sessionStorage.setItem("shoppilot_session_id", sid);
      }
    }
    sessionIdRef.current = sid;
  }, []);

  const triggerToast = useCallback((message: string, type: "success" | "error" = "success") => {
    setToast({ message, type });
    setTimeout(() => {
      setToast((prev) => (prev?.message === message ? null : prev));
    }, 3200);
  }, []);

  const updateTargetAssistant = useCallback(
    (updater: (msg: ChatMessage) => ChatMessage) => {
      const targetId = activeAssistantIdRef.current;
      setMessages((prev) => {
        if (!prev.length) return prev;
        const idx = targetId
          ? prev.findIndex((m) => m.id === targetId && m.role === "assistant")
          : prev.length - 1;
        if (idx < 0 || prev[idx].role !== "assistant") return prev;
        const updated = [...prev];
        updated[idx] = updater(updated[idx]);
        return updated;
      });
    },
    []
  );

  const handleServerEvent = useCallback(
    (data: any) => {
      // Ignore stale events from cancelled/superseded turns
      if (data.request_id && activeRequestIdRef.current && data.request_id !== activeRequestIdRef.current) {
        return;
      }

      switch (data.type) {
        case "thinking_start":
        case "status":
          if (!abortedRef.current) {
            setLiveActivity(data.label || "Thinking...");
          }
          break;

        case "tool_start":
          if (abortedRef.current) break;
          setLiveActivity(data.label || `Running ${data.tool}...`);
          updateTargetAssistant((lastMsg) => {
            const chip: ToolChip = {
              id: `tool-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              tool: String(data.tool || "tool"),
              label: String(data.label || "Searching..."),
              status: "running",
            };
            return { ...lastMsg, toolChips: [...(lastMsg.toolChips || []), chip] };
          });
          break;

        case "tool_end":
          setLiveActivity(null);
          updateTargetAssistant((lastMsg) => {
            if (!lastMsg.toolChips?.length) return lastMsg;
            return {
              ...lastMsg,
              toolChips: lastMsg.toolChips.map((c) =>
                c.tool === data.tool && c.status === "running" ? { ...c, status: "completed" as const } : c
              ),
            };
          });
          break;

        case "products_found":
          if (abortedRef.current) break;
          if (Array.isArray(data.products) && data.products.length > 0) {
            const normalized = data.products.map(normalizeProduct);
            updateTargetAssistant((lastMsg) => {
              const existing = lastMsg.products || [];
              const seen = new Set(existing.map((p) => p.id));
              return {
                ...lastMsg,
                products: [...existing, ...normalized.filter((p: ProductItem) => !seen.has(p.id))].slice(0, 6),
              };
            });
          }
          break;

        case "token": {
          if (abortedRef.current) break;
          const chunk = String(data.token ?? data.content ?? "");
          if (!chunk) break;
          setLiveActivity(null);
          updateTargetAssistant((lastMsg) => ({
            ...lastMsg,
            content: (lastMsg.content || "") + chunk,
            isStreaming: true,
          }));
          break;
        }

        case "done":
        case "message_end":
          isGeneratingRef.current = false;
          setLiveActivity(null);
          setIsGenerating(false);
          updateTargetAssistant((lastMsg) => {
            const finalText = data.content ?? data.full_content;
            const nextContent =
              !abortedRef.current && typeof finalText === "string" && finalText.length > 0 && !lastMsg.content
                ? finalText
                : lastMsg.content;
            return {
              ...lastMsg,
              content: nextContent,
              toolChips: lastMsg.toolChips?.map((c) => ({ ...c, status: "completed" as const })),
              isStreaming: false,
            };
          });
          activeRequestIdRef.current = null;
          activeAssistantIdRef.current = null;
          break;

        case "cleared":
          isGeneratingRef.current = false;
          activeRequestIdRef.current = null;
          activeAssistantIdRef.current = null;
          setMessages([]);
          setIsGenerating(false);
          setLiveActivity(null);
          triggerToast("Started a fresh conversation", "success");
          break;

        case "error":
          isGeneratingRef.current = false;
          setLiveActivity(null);
          setIsGenerating(false);
          triggerToast(data.message || "An error occurred", "error");
          setMessages((prev) => {
            const targetId = activeAssistantIdRef.current;
            const idx = targetId ? prev.findIndex((m) => m.id === targetId && m.role === "assistant") : -1;
            if (idx >= 0 && prev[idx].isStreaming && !prev[idx].content) {
              const updated = [...prev];
              updated[idx] = {
                ...updated[idx],
                content: `⚠️ ${data.message || "An unexpected error occurred."}`,
                isStreaming: false,
              };
              return updated;
            }
            return [
              ...prev,
              {
                id: "err-" + Date.now(),
                role: "assistant",
                content: `⚠️ ${data.message || "An unexpected error occurred."}`,
                isStreaming: false,
                timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
              },
            ];
          });
          activeRequestIdRef.current = null;
          activeAssistantIdRef.current = null;
          break;
      }
    },
    [triggerToast, updateTargetAssistant]
  );

  const scheduleReconnect = useCallback((connectFn: () => void) => {
    if (reconnectTimeoutRef.current) return;
    const delay = Math.min(1000 * Math.pow(1.5, reconnectAttemptsRef.current), 10000);
    reconnectAttemptsRef.current += 1;
    reconnectTimeoutRef.current = setTimeout(() => {
      reconnectTimeoutRef.current = null;
      connectFn();
    }, delay);
  }, []);

  const connect = useCallback(() => {
    if (typeof window === "undefined") return;

    const wsBase = getWsBaseUrl();
    const sid = sessionIdRef.current || sessionStorage.getItem("shoppilot_session_id") || "sp-session";
    const wsUrl = `${wsBase}/ws/chat/${sid}`;

    setStatus("connecting");

    try {
      const ws = new WebSocket(wsUrl);
      socketRef.current = ws;

      ws.onopen = () => {
        reconnectAttemptsRef.current = 0;
        setStatus("connected");
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          handleServerEvent(data);
        } catch (err) {
          console.error("Error parsing WebSocket event:", err);
        }
      };

      ws.onclose = () => {
        isGeneratingRef.current = false;
        setStatus("disconnected");
        setIsGenerating(false);
        setLiveActivity(null);
        scheduleReconnect(connect);
      };

      ws.onerror = () => {
        ws.close();
      };
    } catch {
      scheduleReconnect(connect);
    }
  }, [handleServerEvent, scheduleReconnect]);

  useEffect(() => {
    connect();
    return () => {
      if (reconnectTimeoutRef.current) clearTimeout(reconnectTimeoutRef.current);
      if (socketRef.current) socketRef.current.close();
    };
  }, [connect]);

  const sendMessage = useCallback(
    (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      if (isGeneratingRef.current) {
        triggerToast("Please wait for the current response or click Stop", "error");
        return;
      }
      if (!socketRef.current || socketRef.current.readyState !== WebSocket.OPEN) {
        triggerToast("Server disconnected. Reconnecting...", "error");
        return;
      }

      abortedRef.current = false;
      isGeneratingRef.current = true;
      const timestamp = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      const requestId = `req-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      const aiMsgId = `ai-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;

      activeRequestIdRef.current = requestId;
      activeAssistantIdRef.current = aiMsgId;

      const userMsg: ChatMessage = {
        id: "user-" + Date.now(),
        role: "user",
        content: trimmed,
        timestamp,
      };

      const aiMsg: ChatMessage = {
        id: aiMsgId,
        role: "assistant",
        content: "",
        isStreaming: true,
        timestamp,
      };

      setMessages((prev) => [...prev, userMsg, aiMsg]);
      setIsGenerating(true);

      socketRef.current.send(
        JSON.stringify({
          type: "message",
          message: trimmed,
          request_id: requestId,
        })
      );
    },
    [triggerToast]
  );

  const clearChat = useCallback(() => {
    abortedRef.current = false;
    isGeneratingRef.current = false;
    activeRequestIdRef.current = null;
    activeAssistantIdRef.current = null;
    if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({ type: "clear" }));
    } else {
      setMessages([]);
      setIsGenerating(false);
    }
  }, []);

  const stopGeneration = useCallback(() => {
    abortedRef.current = true;
    isGeneratingRef.current = false;
    setIsGenerating(false);
    setLiveActivity(null);
    if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({ type: "stop" }));
    }
    updateTargetAssistant((msg) => ({ ...msg, isStreaming: false }));
    activeRequestIdRef.current = null;
    activeAssistantIdRef.current = null;
  }, [updateTargetAssistant]);

  return {
    status,
    messages,
    liveActivity,
    isGenerating,
    toast,
    sendMessage,
    clearChat,
    stopGeneration,
  };
}
