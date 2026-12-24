"use client";

import React from "react";
import { Star, FileText, MessageSquareQuote } from "lucide-react";
import { ProductItem } from "@/types/chat";

interface ProductCardProps {
  product: ProductItem;
  disabled?: boolean;
  onAskDetails: (title: string) => void;
  onAskReviews: (title: string) => void;
}

export function ProductCard({ product, disabled = false, onAskDetails, onAskReviews }: ProductCardProps) {
  const title = product.title || product.name || "Product";
  const formattedPrice = `₹${Number(product.price).toLocaleString("en-IN")}`;
  const stockStatus = product.stock_status || (product.in_stock ? "in_stock" : "out_of_stock");

  const stockBadge =
    stockStatus === "out_of_stock"
      ? { label: "Out of Stock", cls: "text-rose-400 bg-rose-500/10 border-rose-500/25" }
      : stockStatus === "low_stock"
      ? { label: "Low Stock", cls: "text-amber-300 bg-amber-500/10 border-amber-500/25" }
      : { label: "In Stock", cls: "text-emerald-400 bg-emerald-500/10 border-emerald-500/25" };

  const specEntries = Object.entries(product.attributes || {})
    .filter(([k, v]) => k !== "model" && v !== null && v !== undefined && String(v).length < 28)
    .slice(0, 4);

  return (
    <div className="bg-[#161F30] border border-white/10 hover:border-indigo-500/40 rounded-xl p-4 flex flex-col justify-between transition-all duration-200 shadow-md group">
      <div>
        <div className="flex items-center justify-between gap-2 mb-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-white/5 text-gray-300 truncate">
              {(product.category || "product").replace(/_/g, " ")}
            </span>
            {product.id > 0 && (
              <span className="text-[10px] font-mono text-indigo-300 bg-indigo-500/10 border border-indigo-500/25 px-1.5 py-0.5 rounded">
                PID:{product.id}
              </span>
            )}
          </div>
          <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border whitespace-nowrap ${stockBadge.cls}`}>
            {stockBadge.label}
          </span>
        </div>

        <h4 className="text-sm font-bold text-white leading-snug line-clamp-2 mb-1 group-hover:text-indigo-200 transition">
          {title}
        </h4>
        <p className="text-xs text-gray-400 mb-2">{product.brand || ""}</p>

        <div className="flex items-center justify-between gap-2 mb-3">
          <span className="text-lg font-extrabold text-white">{formattedPrice}</span>
          {product.rating !== undefined && (
            <div className="flex items-center gap-1 text-xs text-amber-400">
              <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
              <span className="font-bold">{Number(product.rating).toFixed(1)}</span>
            </div>
          )}
        </div>

        {specEntries.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mb-3">
            {specEntries.map(([k, v]) => (
              <span
                key={k}
                className="text-[10px] px-2 py-0.5 rounded bg-black/30 border border-white/5 text-gray-300"
              >
                <span className="text-gray-500">{k.replace(/_/g, " ")}:</span> {String(v)}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2 pt-1">
        <button
          type="button"
          disabled={disabled}
          onClick={() =>
            onAskDetails(
              product.id > 0
                ? `Tell me full specifications and price for PID:${product.id} (${title})`
                : `Tell me full specifications and price for ${title}`
            )
          }
          className="flex items-center justify-center gap-1.5 px-2.5 py-2 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/35 disabled:opacity-45 disabled:cursor-not-allowed border border-indigo-500/35 text-indigo-200 hover:text-white text-xs font-semibold transition"
        >
          <FileText className="w-3.5 h-3.5" />
          <span>Full Specs</span>
        </button>

        <button
          type="button"
          disabled={disabled}
          onClick={() =>
            onAskReviews(
              product.id > 0
                ? `What do customer reviews say about PID:${product.id} (${title})?`
                : `What do customer reviews say about ${title}?`
            )
          }
          className="flex items-center justify-center gap-1.5 px-2.5 py-2 rounded-lg bg-white/5 hover:bg-white/10 disabled:opacity-45 disabled:cursor-not-allowed border border-white/10 text-gray-300 hover:text-white text-xs font-semibold transition"
        >
          <MessageSquareQuote className="w-3.5 h-3.5" />
          <span>Reviews</span>
        </button>
      </div>
    </div>
  );
}
