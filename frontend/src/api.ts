// Backend ile iletisim: JWT token localStorage'da tutulur.
const TOKEN_KEY = "naropel_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY) || "";
export const setToken = (t: string) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;

function url(path: string, query?: Query) {
  const u = new URL("/api" + path, window.location.origin);
  if (query) for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== "") u.searchParams.set(k, String(v));
  return u.toString();
}

async function request<T>(method: string, path: string, body?: unknown, query?: Query): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = "Bearer " + token;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(url(path, query), { method, headers, body: payload });
  if (res.status === 401 && path !== "/auth/login") {
    setToken("");
    window.dispatchEvent(new Event("naropel:logout"));
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: { msg: string }) => d.msg).join(", ") : msg;
    } catch {
      /* metin degil */
    }
    throw new ApiError(res.status, msg || "İşlem başarısız");
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}

export const api = {
  get: <T = any>(path: string, query?: Query) => request<T>("GET", path, undefined, query),
  post: <T = any>(path: string, body?: unknown, query?: Query) => request<T>("POST", path, body ?? {}, query),
  put: <T = any>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  del: <T = any>(path: string) => request<T>("DELETE", path),
  blob: (method: string, path: string, body?: unknown, query?: Query) => request<Blob>(method, path, body, query),
};

/** Yetkili dosya acma (PDF/Excel): blob olarak alip yeni sekmede acar ya da indirir. */
export async function openFile(path: string, query?: Query, download?: string, method = "GET", body?: unknown) {
  const blob = await api.blob(method, path, body, query);
  const href = URL.createObjectURL(blob);
  if (download) {
    const a = document.createElement("a");
    a.href = href;
    a.download = download;
    a.click();
  } else window.open(href, "_blank");
  setTimeout(() => URL.revokeObjectURL(href), 60_000);
}
