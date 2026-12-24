"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";
import { useShoppingWebSocket } from "@/hooks/useShoppingWebSocket";
import { Header } from "@/components/Header";
import { WelcomeHero } from "@/components/WelcomeHero";
import { MessageItem } from "@/components/MessageItem";
import { Composer } from "@/components/Composer";
import { CatalogDrawer } from "@/components/CatalogDrawer";

export default function Home() {
  const {
    status,
    messages,
    liveActivity,
    isGenerating,
    toast,
    sendMessage,
    clearChat,
    stopGeneration,
  } = useShoppingWebSocket();

  const [drawerTab, setDrawerTab] = useState<"catalogue" | "policy" | null>(null);
  const [showScrollBottom, setShowScrollBottom] = useState(false);

  const scrollContainerRef = useRef<HTMLElement | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const autoScrollRef = useRef(true);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    autoScrollRef.current = true;
    setShowScrollBottom(false);
    messagesEndRef.current?.scrollIntoView({ behavior });
  }, []);

  const handleScroll = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const isNearBottom = distanceFromBottom < 90;
    autoScrollRef.current = isNearBottom;
    setShowScrollBottom(!isNearBottom && messages.length > 0);
  }, [messages.length]);

  useEffect(() => {
    if (autoScrollRef.current) {
      messagesEndRef.current?.scrollIntoView({
        behavior: isGenerating ? "auto" : "smooth",
      });
    }
  }, [messages, liveActivity, isGenerating]);

  const handleSend = useCallback(
    (text: string) => {
      autoScrollRef.current = true;
      setShowScrollBottom(false);
      sendMessage(text);
    },
    [sendMessage]
  );

  return (
    <div className="flex flex-col h-screen max-h-screen bg-[#0B0F19] text-slate-100 overflow-hidden font-sans">
      <Header
        status={status}
        onOpenCatalog={() => setDrawerTab("catalogue")}
        onOpenPolicy={() => setDrawerTab("policy")}
        onClearChat={clearChat}
      />

      {/* Toast Notification */}
      {toast && (
        <div
          className={`fixed top-20 left-1/2 -translate-x-1/2 z-50 bg-slate-900/95 backdrop-blur-md px-4 py-2 rounded-full text-xs font-semibold shadow-2xl animate-fadeIn border ${
            toast.type === "error"
              ? "border-rose-500/40 text-rose-200"
              : "border-blue-500/40 text-blue-200"
          }`}
        >
          {toast.message}
        </div>
      )}

      {/* Main Chat Container */}
      <main
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-4 sm:px-6 pt-6 pb-8 relative"
      >
        <div className="max-w-3xl mx-auto flex flex-col gap-6">
          {messages.length === 0 ? (
            <WelcomeHero onSelectPrompt={handleSend} />
          ) : (
            messages.map((msg) => (
              <MessageItem
                key={msg.id}
                message={msg}
                isGenerating={isGenerating}
                onSendQuery={handleSend}
              />
            ))
          )}

          {/* Subtle status bar when waiting before tool/token output arrives */}
          {liveActivity && (
            <div className="flex items-center gap-2 text-xs text-blue-300/90 pl-11 animate-fadeIn">
              <span className="w-2 h-2 rounded-full bg-blue-400 animate-ping" />
              <span>{liveActivity}</span>
            </div>
          )}

          <div ref={messagesEndRef} className="h-4" />
        </div>

        {/* Scroll-to-Bottom Button when user scrolls up mid-stream */}
        {showScrollBottom && (
          <button
            type="button"
            onClick={() => scrollToBottom("smooth")}
            className="fixed bottom-28 right-6 sm:right-10 z-20 p-2.5 rounded-full bg-slate-800/90 hover:bg-slate-700 border border-white/15 text-slate-200 shadow-xl backdrop-blur-md transition"
            title="Scroll to bottom"
          >
            <ArrowDown className="w-4 h-4" />
          </button>
        )}
      </main>

      <Composer
        isGenerating={isGenerating}
        isConnected={status === "connected"}
        onSendMessage={handleSend}
        onStopGeneration={stopGeneration}
      />

      <CatalogDrawer
        isOpen={drawerTab !== null}
        initialTab={drawerTab ?? "catalogue"}
        onClose={() => setDrawerTab(null)}
        onSelectQuery={handleSend}
      />
    </div>
  );
}
