import { create } from "zustand";
import type { User } from "../api/types";

interface AuthState {
  accessToken: string | null;
  user: User | null;
  setAccessToken: (token: string | null) => void;
  setUser: (u: User | null) => void;
  clear: () => void;
}

/**
 * Phiên đăng nhập phía client (docs/08 T13).
 *
 * Access token chỉ nằm trong memory: không ghi localStorage, nên script lạ (XSS) không đọc lại
 * được từ storage và token mất khi tải lại trang. Lúc đó SPA gọi /auth/refresh: refresh token
 * nằm trong cookie HttpOnly `cr_refresh` mà JavaScript không đọc được, trình duyệt tự gửi kèm.
 */
export const useAuth = create<AuthState>()((set) => ({
  accessToken: null,
  user: null,
  setAccessToken: (accessToken) => set({ accessToken }),
  setUser: (user) => set({ user }),
  clear: () => set({ accessToken: null, user: null }),
}));
