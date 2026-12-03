const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Authenticated JSON request. Throws ApiError with the server's message on failure. */
export async function api<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(typeof init.body === "string" ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError(0, "Can't reach Enterprise Data & Knowledge Portal. Check your connection and try again.");
  }
  if (!res.ok) {
    const detail = await res
      .json()
      .then((d) => (typeof d.detail === "string" ? d.detail : d.detail?.[0]?.msg))
      .catch(() => null);
    throw new ApiError(res.status, detail ?? `Request failed (${res.status})`);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

/** Authenticated download of a file (e.g. to show in a viewer). Throws ApiError like api(). */
export async function apiBlob(token: string, path: string): Promise<Blob> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${token}` } });
  } catch {
    throw new ApiError(0, "Can't reach Enterprise Data & Knowledge Portal. Check your connection and try again.");
  }
  if (!res.ok) {
    const detail = await res.json().then((d) => (typeof d.detail === "string" ? d.detail : null)).catch(() => null);
    throw new ApiError(res.status, detail ?? `Request failed (${res.status})`);
  }
  return res.blob();
}
