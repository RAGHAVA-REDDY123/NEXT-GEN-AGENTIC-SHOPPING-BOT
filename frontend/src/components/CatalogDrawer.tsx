"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  Package,
  RefreshCw,
  Search,
  ShieldCheck,
  Star,
  X,
} from "lucide-react";
import { PolicySectionItem, ProductItem } from "@/types/chat";
import { getApiBaseUrl } from "@/lib/backendUrl";

interface CatalogDrawerProps {
  isOpen: boolean;
  initialTab?: "catalogue" | "policy";
  onClose: () => void;
  onSelectQuery: (query: string) => void;
}

const API_BASE = getApiBaseUrl();

function getStockBadge(stockStatus?: string, inStock?: boolean) {
  const normalized = (stockStatus || (inStock ? "in_stock" : "out_of_stock")).toLowerCase();
  if (normalized === "out_of_stock" || inStock === false) {
    return { label: "Out of Stock", cls: "text-rose-400 bg-rose-500/10 border-rose-500/25" };
  }
  if (normalized === "low_stock") {
    return { label: "Low Stock", cls: "text-amber-400 bg-amber-500/10 border-amber-500/25" };
  }
  return { label: "In Stock", cls: "text-emerald-400 bg-emerald-500/10 border-emerald-500/25" };
}

export function CatalogDrawer({
  isOpen,
  initialTab = "catalogue",
  onClose,
  onSelectQuery,
}: CatalogDrawerProps) {
  const [activeTab, setActiveTab] = useState<"catalogue" | "policy">(initialTab);
  const [products, setProducts] = useState<ProductItem[]>([]);
  const [policies, setPolicies] = useState<PolicySectionItem[]>([]);
  const [filterText, setFilterText] = useState("");
  const [isLoadingProducts, setIsLoadingProducts] = useState(false);
  const [isLoadingPolicy, setIsLoadingPolicy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen) {
      setActiveTab(initialTab);
    }
  }, [isOpen, initialTab]);

  const fetchProducts = async () => {
    setIsLoadingProducts(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/products/featured?limit=16`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setProducts(Array.isArray(data.products) ? data.products : []);
    } catch {
      setError("Could not connect to backend API.");
    } finally {
      setIsLoadingProducts(false);
    }
  };

  const fetchPolicies = async () => {
    setIsLoadingPolicy(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/policy`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setPolicies(Array.isArray(data.sections) ? data.sections : []);
    } catch {
      setError("Could not load store policies from backend API.");
    } finally {
      setIsLoadingPolicy(false);
    }
  };

  useEffect(() => {
    if (!isOpen) return;
    if (activeTab === "catalogue" && products.length === 0) {
      fetchProducts();
    } else if (activeTab === "policy" && policies.length === 0) {
      fetchPolicies();
    }
  }, [isOpen, activeTab]);

  const filteredProducts = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    if (!q) return products;
    return products.filter((p) => {
      const title = (p.title || p.name || "").toLowerCase();
      const cat = (p.category || "").toLowerCase();
      const brand = (p.brand || "").toLowerCase();
      return title.includes(q) || cat.includes(q) || brand.includes(q);
    });
  }, [products, filterText]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-sm animate-fadeIn">
      <div className="relative w-full max-w-md bg-[#0F172A] border-l border-slate-800 h-full flex flex-col shadow-2xl animate-slideLeft">
        {/* Top Header */}
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            {activeTab === "catalogue" ? (
              <Package className="w-5 h-5 text-blue-400" />
            ) : (
              <ShieldCheck className="w-5 h-5 text-emerald-400" />
            )}
            <h2 className="text-base font-bold text-slate-100">
              {activeTab === "catalogue" ? "Featured Catalogue" : "Official Store Policies"}
            </h2>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              onClick={activeTab === "catalogue" ? fetchProducts : fetchPolicies}
              className="p-1.5 text-slate-400 hover:text-slate-200 hover:bg-slate-800 rounded-lg transition-colors"
              title="Refresh"
            >
              <RefreshCw
                className={`w-4 h-4 ${
                  isLoadingProducts || isLoadingPolicy ? "animate-spin" : ""
                }`}
              />
            </button>
            <button
              onClick={onClose}
              className="p-1.5 text-slate-400 hover:text-slate-200 hover:bg-slate-800 rounded-lg transition-colors"
              title="Close drawer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Switcher Tabs */}
        <div className="px-5 pt-3 pb-2 border-b border-slate-800/80 flex gap-2">
          <button
            onClick={() => setActiveTab("catalogue")}
            className={`flex-1 py-2 rounded-lg text-xs font-semibold transition-all border ${
              activeTab === "catalogue"
                ? "bg-blue-600/20 text-blue-300 border-blue-500/40"
                : "bg-slate-900/50 text-slate-400 border-slate-800 hover:text-slate-200"
            }`}
          >
            Catalogue Sample
          </button>
          <button
            onClick={() => setActiveTab("policy")}
            className={`flex-1 py-2 rounded-lg text-xs font-semibold transition-all border ${
              activeTab === "policy"
                ? "bg-emerald-600/20 text-emerald-300 border-emerald-500/40"
                : "bg-slate-900/50 text-slate-400 border-slate-800 hover:text-slate-200"
            }`}
          >
            Store Policies ({policies.length || 7})
          </button>
        </div>

        {/* Catalogue Filter Bar */}
        {activeTab === "catalogue" && (
          <div className="px-5 pt-3">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                placeholder="Filter sample items by title, brand, category..."
                className="w-full pl-8 pr-3 py-2 text-xs bg-slate-900/80 border border-slate-800 rounded-xl text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500/50"
              />
            </div>
          </div>
        )}

        {/* Drawer Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/25 text-xs text-rose-300">
              {error}
            </div>
          )}

          {activeTab === "catalogue" ? (
            isLoadingProducts && products.length === 0 ? (
              <div className="py-12 text-center text-slate-400 text-sm">
                Loading featured products...
              </div>
            ) : filteredProducts.length === 0 ? (
              <div className="py-10 text-center space-y-3">
                <p className="text-sm text-slate-400">
                  No featured items match &ldquo;{filterText}&rdquo;.
                </p>
                {filterText.trim() && (
                  <button
                    onClick={() => {
                      onSelectQuery(`Search catalogue for ${filterText.trim()}`);
                      onClose();
                    }}
                    className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-xs font-semibold text-white transition-colors"
                  >
                    Search full 5,000 products in chat
                  </button>
                )}
              </div>
            ) : (
              filteredProducts.map((p) => {
                const displayId = p.pid ?? p.id;
                const displayTitle = p.title || p.name || `Product #${displayId}`;
                const badge = getStockBadge(p.stock_status, p.in_stock);

                return (
                  <div
                    key={displayId}
                    onClick={() => {
                      onSelectQuery(
                        `Tell me full specs, price, stock status, and buyer reviews for PID:${displayId} (${displayTitle})`
                      );
                      onClose();
                    }}
                    className="p-3.5 rounded-xl bg-slate-800/40 hover:bg-slate-800/80 border border-slate-800 hover:border-blue-500/30 transition-all cursor-pointer group"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-[10px] font-mono text-slate-400 bg-slate-900 px-1.5 py-0.5 rounded border border-slate-800">
                        PID:{displayId}
                      </span>
                      <span className={`text-[10px] px-2 py-0.5 rounded-full border ${badge.cls}`}>
                        {badge.label}
                      </span>
                    </div>

                    <div className="mt-1.5 flex items-start justify-between gap-3">
                      <div>
                        <h4 className="text-sm font-semibold text-slate-100 group-hover:text-blue-400 transition-colors leading-snug">
                          {displayTitle}
                        </h4>
                        <p className="text-[11px] text-slate-400 mt-0.5">
                          {[p.brand, p.category].filter(Boolean).join(" • ")}
                        </p>
                      </div>
                      <span className="text-sm font-bold text-slate-100 whitespace-nowrap">
                        ₹{Number(p.price || 0).toLocaleString("en-IN")}
                      </span>
                    </div>

                    {typeof p.rating === "number" && (
                      <div className="mt-2 flex items-center gap-1 text-[11px] text-amber-400">
                        <Star className="w-3 h-3 fill-amber-400" />
                        <span>{p.rating.toFixed(1)}</span>
                        {typeof p.review_count === "number" && (
                          <span className="text-slate-500">({p.review_count} reviews)</span>
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )
          ) : isLoadingPolicy && policies.length === 0 ? (
            <div className="py-12 text-center text-slate-400 text-sm">
              Loading store policy sections...
            </div>
          ) : (
            policies.map((section) => (
              <div
                key={section.section_code}
                className="p-4 rounded-xl bg-slate-800/40 border border-slate-800 space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-mono font-semibold text-emerald-300 bg-emerald-500/10 border border-emerald-500/25 px-2 py-0.5 rounded">
                    {section.section_code}
                  </span>
                  <span className="text-[11px] uppercase tracking-wide text-slate-400">
                    {section.category}
                  </span>
                </div>
                <h4 className="text-sm font-semibold text-slate-100">{section.title}</h4>
                <p className="text-xs text-slate-300 leading-relaxed whitespace-pre-line">
                  {section.content}
                </p>
                <button
                  onClick={() => {
                    onSelectQuery(`Explain ${section.title} (${section.section_code}) in detail`);
                    onClose();
                  }}
                  className="text-[11px] font-medium text-blue-400 hover:text-blue-300 transition-colors"
                >
                  Ask concierge about this policy →
                </button>
              </div>
            ))
          )}
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-slate-800 bg-slate-900/60 flex items-center justify-between text-[11px] text-slate-400">
          <span>
            {activeTab === "catalogue"
              ? "Showing top sample • 5,000 products indexed in DB"
              : "Grounded directly in store_policy_sections"}
          </span>
        </div>
      </div>
    </div>
  );
}
