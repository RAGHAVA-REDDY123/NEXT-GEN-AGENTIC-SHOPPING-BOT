"use client";

import React from "react";
import { Sparkles, Layers, ShieldCheck, SquarePen } from "lucide-react";
import { ConnectionStatus } from "@/types/chat";

interface HeaderProps {
  status: ConnectionStatus;
  onOpenCatalog: () => void;
  onOpenPolicy: () => void;
  onClearChat: () => void;
}

export function Header({ status, onOpenCatalog, onOpenPolicy, onClearChat }: HeaderProps) {
  const statusDot =
    status === "connected"
      ? "bg-emerald-400"
      : status === "connecting"
      ? "bg-amber-400 animate-pulse"
      : "bg-rose-400";

  const statusText =
    status === "connected" ? "Live" : status === "connecting" ? "Connecting" : "Offline";

  return (
    <header className="h-14 px-4 sm:px-6 flex items-center justify-between border-b border-white/10 bg-[#0B0F19]/90 backdrop-blur-md sticky top-0 z-20">
      <div className="flex items-center gap-3">
        <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-indigo-500 via-purple-500 to-cyan-500 flex items-center justify-center shadow-md shadow-indigo-500/20">
          <Sparkles className="w-4 h-4 text-white" />
        </div>
        <div className="flex items-center gap-2.5">
          <h1 className="text-base sm:text-lg font-bold tracking-tight text-white">
            ShopPilot <span className="text-indigo-400">AI</span>
          </h1>
          <span className="hidden sm:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-white/5 border border-white/10 text-[11px] text-gray-300">
            <span className={`w-1.5 h-1.5 rounded-full ${statusDot}`} />
            {statusText}
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <button
          onClick={onOpenCatalog}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-xs font-medium text-gray-200 hover:text-white transition"
        >
          <Layers className="w-3.5 h-3.5 text-indigo-400" />
          <span className="hidden sm:inline">Catalogue</span>
        </button>

        <button
          onClick={onOpenPolicy}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-xs font-medium text-gray-200 hover:text-white transition"
        >
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
          <span className="hidden sm:inline">Policies</span>
        </button>

        <button
          onClick={onClearChat}
          title="New Chat"
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/30 border border-indigo-500/40 text-xs font-semibold text-indigo-200 hover:text-white transition active:scale-95"
        >
          <SquarePen className="w-3.5 h-3.5" />
          <span>New Chat</span>
        </button>
      </div>
    </header>
  );
}
