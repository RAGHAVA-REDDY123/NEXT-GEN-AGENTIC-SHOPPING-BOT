export interface ProductItem {
  id: number;
  pid?: number;
  title: string;
  name?: string;
  sku?: string;
  slug?: string;
  brand?: string;
  category?: string;
  price: number;
  stock_status?: "in_stock" | "low_stock" | "out_of_stock" | string;
  in_stock: boolean;
  rating?: number;
  review_count?: number;
  attributes?: Record<string, string | number | boolean>;
}

export interface PolicySectionItem {
  section_code: string;
  category: string;
  title: string;
  content: string;
}

export interface ToolChip {
  id: string;
  tool: string;
  label: string;
  status: "running" | "completed";
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  isStreaming?: boolean;
  products?: ProductItem[];
  toolChips?: ToolChip[];
  timestamp: string;
}

export type ConnectionStatus = "connecting" | "connected" | "disconnected";
