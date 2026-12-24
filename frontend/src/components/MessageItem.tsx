"use client";

import React, { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, CheckCircle2, Copy, Loader2, Sparkles, User } from "lucide-react";
import { ChatMessage } from "@/types/chat";
import { ProductCard } from "./ProductCard";

interface MessageItemProps {
  message: ChatMessage;
  isGenerating?: boolean;
  onSendQuery: (query: string) => void;
}

export function MessageItem({ message, isGenerating = false, onSendQuery }: MessageItemProps) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === "user";

  const handleCopy = async () => {
    if (!message.content) return;
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failures in restricted contexts
    }
  };

  if (isUser) {
    return (
      <div className="flex justify-end items-start gap-3 animate-fadeIn">
        <div className="max-w-[82%] sm:max-w-[72%] bg-gradient-to-br from-blue-600 to-indigo-600 text-white px-4 py-3 rounded-2xl rounded-tr-sm shadow-lg shadow-blue-950/30 text-sm sm:text-[15px] leading-relaxed whitespace-pre-wrap break-words">
          {message.content}
        </div>
        <div className="w-8 h-8 rounded-full bg-slate-800 border border-slate-700 flex items-center justify-center shrink-0 mt-0.5">
          <User className="w-4 h-4 text-slate-300" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-3 sm:gap-4 animate-fadeIn group">
      <div
        className={`w-8 h-8 rounded-xl border flex items-center justify-center shrink-0 mt-0.5 shadow-sm ${
          message.isStreaming
            ? "bg-blue-600/25 border-blue-400/50 animate-pulse"
            : "bg-gradient-to-br from-blue-600/20 to-indigo-600/20 border-blue-500/30"
        }`}
      >
        <Sparkles className="w-4 h-4 text-blue-400" />
      </div>

      <div className="flex-1 min-w-0 space-y-3">
        {/* Header bar */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold text-slate-200 tracking-wide">
              ShopPilot AI
            </span>
            <span className="text-[11px] text-slate-500">{message.timestamp}</span>
          </div>

          {message.content && !message.isStreaming && (
            <button
              onClick={handleCopy}
              className="opacity-0 group-hover:opacity-100 focus:opacity-100 flex items-center gap-1 px-2 py-1 rounded-md text-[11px] text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 transition"
              title="Copy response"
            >
              {copied ? (
                <>
                  <Check className="w-3 h-3 text-emerald-400" />
                  <span className="text-emerald-400">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-3 h-3" />
                  <span>Copy</span>
                </>
              )}
            </button>
          )}
        </div>

        {/* Live Tool Execution Badges */}
        {message.toolChips && message.toolChips.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {message.toolChips.map((chip) => (
              <div
                key={chip.id}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs border transition-all ${
                  chip.status === "running"
                    ? "bg-blue-500/10 border-blue-500/30 text-blue-300"
                    : "bg-emerald-500/10 border-emerald-500/25 text-emerald-300"
                }`}
              >
                {chip.status === "running" ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : (
                  <CheckCircle2 className="w-3 h-3" />
                )}
                <span>{chip.label}</span>
              </div>
            ))}
          </div>
        )}

        {/* ChatGPT-style Streaming Text / Thinking Loader */}
        {message.isStreaming && !message.content ? (
          <div className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-2xl bg-slate-900/60 border border-slate-800/80 text-xs text-slate-400">
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-blue-400 animate-bounce [animation-delay:-0.3s]" />
              <span className="w-1.5 h-1.5 rounded-full bg-blue-400 animate-bounce [animation-delay:-0.15s]" />
              <span className="w-1.5 h-1.5 rounded-full bg-blue-400 animate-bounce" />
            </span>
            <span>Preparing grounded answer...</span>
          </div>
        ) : (
          <div
            className={`text-slate-200 text-sm sm:text-[15px] leading-relaxed markdown-prose ${
              message.isStreaming ? "streaming-prose" : ""
            }`}
          >
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                table: ({ children }) => (
                  <div className="overflow-x-auto my-3 rounded-xl border border-slate-800 bg-slate-950/40">
                    <table className="w-full text-xs sm:text-sm text-left border-collapse">
                      {children}
                    </table>
                  </div>
                ),
                thead: ({ children }) => (
                  <thead className="bg-slate-900/80 text-slate-300 uppercase text-[11px] tracking-wider">
                    {children}
                  </thead>
                ),
                th: ({ children }) => (
                  <th className="px-3.5 py-2.5 font-semibold border-b border-slate-800">
                    {children}
                  </th>
                ),
                td: ({ children }) => (
                  <td className="px-3.5 py-2.5 border-b border-slate-800/60 text-slate-200">
                    {children}
                  </td>
                ),
                code: ({ children, className }) => {
                  const isInline = !className;
                  if (isInline) {
                    return (
                      <code className="px-1.5 py-0.5 rounded bg-slate-800/90 text-blue-300 font-mono text-[12px]">
                        {children}
                      </code>
                    );
                  }
                  return (
                    <code className="block p-3.5 rounded-xl bg-slate-950 border border-slate-800 text-slate-200 font-mono text-xs overflow-x-auto my-2">
                      {children}
                    </code>
                  );
                },
                a: ({ children, href }) => (
                  <a
                    href={href}
                    target="_blank"
                    rel="noreferrer"
                    className="text-blue-400 hover:text-blue-300 underline underline-offset-2"
                  >
                    {children}
                  </a>
                ),
              }}
            >
              {message.content}
            </ReactMarkdown>
          </div>
        )}

        {/* Grounded Product Cards Grid */}
        {message.products && message.products.length > 0 && (
          <div className="pt-1">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
              Matched Catalogue Items ({message.products.length})
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {message.products.map((prod, idx) => (
                <ProductCard
                  key={`${prod.id}-${idx}`}
                  product={prod}
                  disabled={isGenerating}
                  onAskDetails={onSendQuery}
                  onAskReviews={onSendQuery}
                />
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
