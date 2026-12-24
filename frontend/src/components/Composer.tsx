"use client";

import React, { useRef, useState } from "react";
import { Send, Square } from "lucide-react";

interface ComposerProps {
  isGenerating: boolean;
  isConnected?: boolean;
  onSendMessage: (text: string) => void;
  onStopGeneration: () => void;
}

export function Composer({
  isGenerating,
  isConnected = true,
  onSendMessage,
  onStopGeneration,
}: ComposerProps) {
  const [input, setInput] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleSend = () => {
    if (!input.trim() || isGenerating) return;
    onSendMessage(input);
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  const handleInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value);
    const target = e.target;
    target.style.height = "auto";
    target.style.height = `${Math.min(target.scrollHeight, 140)}px`;
  };

  return (
    <footer className="px-4 sm:px-6 pb-5 pt-2 bg-gradient-to-t from-[#0B0F19] via-[#0B0F19]/90 to-transparent sticky bottom-0 z-10">
      <div className="max-w-3xl mx-auto flex flex-col gap-2">
        <div className="bg-slate-900/90 border border-white/10 focus-within:border-blue-500/50 rounded-2xl p-2.5 px-4 flex items-end gap-3 shadow-xl transition-all">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={handleInput}
            onKeyDown={handleKeyDown}
            rows={1}
            placeholder="Ask ShopPilot AI — search 5,000+ products, compare specs, check buyer reviews, or ask store policies..."
            className="flex-1 bg-transparent border-none outline-none text-slate-100 text-[14.5px] leading-relaxed resize-none max-h-36 min-h-[26px] py-1 placeholder:text-slate-500 font-sans"
          />

          <div className="flex items-center gap-1.5 flex-shrink-0">
            {isGenerating ? (
              <button
                type="button"
                onClick={onStopGeneration}
                className="flex items-center gap-1.5 px-3 py-2 rounded-xl bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/30 text-rose-300 text-xs font-bold transition"
                title="Stop generating"
              >
                <Square className="w-3.5 h-3.5 fill-rose-400" />
                <span>Stop</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={handleSend}
                disabled={!input.trim()}
                title={isConnected ? "Send message" : "Waiting for connection"}
                className="w-9 h-9 rounded-full bg-blue-600 hover:bg-blue-500 disabled:opacity-30 disabled:cursor-not-allowed text-white flex items-center justify-center transition shadow-md shadow-blue-500/20"
              >
                <Send className="w-4 h-4 ml-0.5" />
              </button>
            )}
          </div>
        </div>

        <div className="flex justify-center items-center gap-3 text-[11px] text-slate-500 px-2">
          <span>
            Press <strong className="text-slate-400">Enter</strong> to send,{" "}
            <strong className="text-slate-400">Shift+Enter</strong> for newline
          </span>
          {!isConnected && (
            <span className="text-amber-400/90">• Reconnecting to concierge server...</span>
          )}
        </div>
      </div>
    </footer>
  );
}
