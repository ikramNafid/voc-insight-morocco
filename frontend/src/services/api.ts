import axios from "axios";

export const TOKEN_KEY = "voc_token";
export const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || "/api/v1", timeout: 60000 });

api.interceptors.request.use((cfg) => {
  const t = localStorage.getItem(TOKEN_KEY);
  if (t) cfg.headers.Authorization = `Bearer ${t}`;
  return cfg;
});
api.interceptors.response.use(
  (r) => r,
  (err) => {
    const onAuthPage = /^\/(login|register|forgot-password|reset-password)?$/.test(window.location.pathname);
    if (err.response?.status === 401 && !onAuthPage && localStorage.getItem(TOKEN_KEY)) {
      localStorage.removeItem(TOKEN_KEY);
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

export const get = <T,>(url: string, params?: object) => api.get<T>(url, { params }).then((r) => r.data);
export const post = <T,>(url: string, body?: object) => api.post<T>(url, body).then((r) => r.data);
export const put = <T,>(url: string, body?: object) => api.put<T>(url, body).then((r) => r.data);
export const patch = <T,>(url: string, body?: object, params?: object) => api.patch<T>(url, body, { params }).then((r) => r.data);

export async function downloadCsv(params: Record<string, string | undefined>) {
  const r = await api.get("/feedbacks/export", { params, responseType: "blob" });
  const url = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = url; a.download = "feedbacks.csv"; a.click();
  URL.revokeObjectURL(url);
}
