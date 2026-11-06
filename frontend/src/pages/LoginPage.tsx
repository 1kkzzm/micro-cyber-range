import { Network } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { TokenPair, User } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import { useAuth } from "../store/auth";

export default function LoginPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const { setTokens, setUser } = useAuth();
  const navigate = useNavigate();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const t = await api<TokenPair>("/auth/login", { method: "POST", body: { username, password } });
      setTokens(t.access_token, t.refresh_token);
      setUser(await api<User>("/auth/me"));
      navigate("/");
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex h-screen items-center justify-center">
      <form onSubmit={submit} className="card w-80 space-y-4">
        <div className="flex items-center gap-2 text-lg font-semibold text-cyan-400">
          <Network /> Micro Cyber Range
        </div>
        <input className="input" placeholder="Username" value={username}
          onChange={(e) => setUsername(e.target.value)} autoFocus />
        <input className="input" placeholder="Password" type="password" value={password}
          onChange={(e) => setPassword(e.target.value)} />
        <button className="btn-primary w-full justify-center" disabled={loading}>
          {loading ? "Đang đăng nhập…" : "Đăng nhập"}
        </button>
        <ApiErrorBox error={error} />
      </form>
    </div>
  );
}
