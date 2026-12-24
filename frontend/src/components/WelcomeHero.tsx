"use client";

import React from "react";
import { Sparkles } from "lucide-react";

interface WelcomeHeroProps {
  onSelectPrompt: (query: string) => void;
}

const POPULAR_PROMPTS = [
  {
    icon: "⚖️",
    title: "Compare Smartphones",
    desc: "OnePlus Nord CE 4 5G vs Nothing Phone 2a 5G",
    query: "Compare OnePlus Nord CE 4 5G vs Nothing Phone 2a 5G",
  },
  {
    icon: "💻",
    title: "16GB RAM Laptops",
    desc: "Best options under ₹50,000 in stock",
    query: "Show me 16GB RAM laptops under ₹50,000 that are currently in stock",
  },
  {
    icon: "🎧",
    title: "Verified Buyer Reviews",
    desc: "Sony WH-CH720N audio & battery feedback",
    query: "What do verified buyer reviews say about Sony WH-CH720N?",
  },
  {
    icon: "🛡️",
    title: "Store Policies",
    desc: "Electronics returns, shipping & warranty rules",
    query: "What are the return window, shipping rules, and warranty policies for electronics?",
  },
];

export function WelcomeHero({ onSelectPrompt }: WelcomeHeroProps) {
  return (
    <div className="text-center py-10 sm:py-14 px-4 max-w-2xl mx-auto flex flex-col items-center animate-fadeIn">
      <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-blue-500/20 to-indigo-500/20 border border-blue-500/30 flex items-center justify-center mb-5 shadow-lg shadow-blue-500/10">
        <Sparkles className="w-8 h-8 text-blue-400" />
      </div>

      <h1 className="text-3xl font-extrabold tracking-tight mb-2.5 bg-gradient-to-r from-white via-blue-100 to-indigo-300 bg-clip-text text-transparent">
        ShopPilot AI Concierge
      </h1>
      <p className="text-sm text-slate-300 leading-relaxed mb-8 max-w-lg">
        Explore 5,000+ multi-variant products across 21 categories, inspect live specs and 10,000 verified buyer reviews, compare models side-by-side, or verify official store policies.
      </p>

      <div className="w-full">
        <div className="text-[11px] font-bold text-slate-500 tracking-wider mb-3 uppercase">
          Try Asking About Products &amp; Policies
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left">
          {POPULAR_PROMPTS.map((p, idx) => (
            <button
              key={idx}
              onClick={() => onSelectPrompt(p.query)}
              className="flex items-center gap-3.5 p-3.5 rounded-xl bg-slate-900/90 border border-white/10 hover:border-blue-500/40 hover:bg-slate-800/80 transition-all duration-200 group shadow-sm hover:shadow-md"
            >
              <span className="text-2xl">{p.icon}</span>
              <div className="flex flex-col">
                <span className="text-xs font-bold text-white group-hover:text-blue-300 transition">
                  {p.title}
                </span>
                <span className="text-[11px] text-slate-400">{p.desc}</span>
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
