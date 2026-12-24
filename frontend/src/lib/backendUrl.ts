export function getApiBaseUrl(): string {
  const explicit = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (explicit) return explicit.replace(/\/+$/, "");

  const host = process.env.NEXT_PUBLIC_BACKEND_HOST?.trim();
  if (host) {
    const scheme = host.startsWith("localhost") || host.startsWith("127.0.0.1") ? "http" : "https";
    return `${scheme}://${host.replace(/\/+$/, "")}`;
  }

  return "http://localhost:8000";
}

export function getWsBaseUrl(): string {
  const explicit = process.env.NEXT_PUBLIC_WS_URL?.trim();
  if (explicit) return explicit.replace(/\/+$/, "");

  const host = process.env.NEXT_PUBLIC_BACKEND_HOST?.trim();
  if (host) {
    const scheme = host.startsWith("localhost") || host.startsWith("127.0.0.1") ? "ws" : "wss";
    return `${scheme}://${host.replace(/\/+$/, "")}`;
  }

  const protocol = typeof window !== "undefined" && window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//localhost:8000`;
}
