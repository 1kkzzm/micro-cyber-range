import { useQueryClient } from "@tanstack/react-query";
import { Network } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { AccessToken, User } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import { useAuth } from "../store/auth";

export default function LoginPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const { setAccessToken, setUser } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      // retry: false — sai mật khẩu cũng trả 401, không được kích hoạt refresh.
      const t = await api<AccessToken>("/auth/login", {
        method: "POST",
        body: { username, password },
        retry: false,
      });
      setAccessToken(t.access_token); // refresh token đã nằm trong cookie HttpOnly
      // Xóa sạch cache còn sót từ phiên/user cũ trước khi nạp dữ liệu mới.
      queryClient.clear();
      setUser(await api<User>("/auth/me"));
      navigate("/");
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-dvh items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4">
        <div className="flex items-center gap-2 text-lg font-semibold text-cyan-400">
          <Network /> Micro Cyber Range
        </div>
        <label className="block text-sm" htmlFor="login-user">Tên đăng nhập</label>
        <input
          id="login-user"
          name="username"
          autoComplete="username"
          required
          className="input"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoFocus
        />
        <label className="block text-sm" htmlFor="login-password">Mật khẩu</label>
        <input
          id="login-password"
          name="password"
          autoComplete="current-password"
          required
          className="input"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <button className="btn-primary w-full justify-center" disabled={loading}>
          {loading ? "Đang đăng nhập…" : "Đăng nhập"}
        </button>
        <ApiErrorBox error={error} />
      </form>
    </div>
  );
}
