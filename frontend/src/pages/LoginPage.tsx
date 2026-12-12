import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Eye, EyeOff, Loader2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { api, ApiError } from "../api/client";
import type { AccessToken, RegistrationReceipt, StudentRegistration, User } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import BrandMark from "../components/ui/BrandMark";
import { useAuth } from "../store/auth";

function formError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409)
      return new Error("That username or email is taken. Try another or sign in.");
    if (error.status === 401) return new Error("Check your username and password.");
    if (error.status === 429)
      return new Error("Too many requests. Please wait a minute and try again.");
  }
  if (error instanceof TypeError)
    return new Error("Could not reach the server. Check your connection and try again.");
  return error;
}

export default function LoginPage({ registering = false }: { registering?: boolean }) {
  const location = useLocation();
  const registered =
    typeof location.state?.registered === "string" ? location.state.registered : "";
  const [visible, setVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { setUser, setAccessToken } = useAuth();

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (loading) return;
    const fields = new FormData(e.currentTarget);
    const username = String(fields.get("username")).trim();
    const password = String(fields.get("password"));
    if (registering && password !== fields.get("confirm")) {
      setError(new Error("The passwords do not match."));
      e.currentTarget.querySelector<HTMLInputElement>("#confirm")?.focus();
      return;
    }
    setError(null);
    setLoading(true);
    try {
      if (registering) {
        const created = await api<RegistrationReceipt>("/auth/register", {
          method: "POST",
          retry: false,
          body: {
            username,
            password,
            full_name: String(fields.get("full_name")).trim(),
            email: String(fields.get("email")).trim(),
          } satisfies StudentRegistration,
        });
        await navigate("/login", { replace: true, state: { registered: created.username } });
        return;
      }
      const token = await api<AccessToken>("/auth/login", {
        method: "POST",
        body: { username, password },
        retry: false,
      });
      setAccessToken(token.access_token);
      queryClient.clear();
      try {
        setUser(await api<User>("/auth/me"));
      } catch (err) {
        useAuth.getState().clear();
        throw err;
      }
      await navigate("/", { replace: true });
    } catch (err) {
      setError(formError(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-shell">
      <main className="auth-main" data-registering={registering}>
        <div className="flex items-center gap-3 text-lg font-semibold tracking-tight">
          <BrandMark size={32} /> Micro Cyber Range
        </div>
        <div className="auth-form">
          <h1>{registering ? "Create account" : "Sign in"}</h1>
          <p className="mb-6 mt-2 text-muted">
            {registering
              ? "Register as a student to receive assigned labs."
              : "Access your assigned labs and track progress."}
          </p>
          {registered && !error && (
            <div role="status" className="notice notice-ok mb-5">
              <CheckCircle2 size={17} /> Account created. Sign in to continue.
            </div>
          )}
          <form onSubmit={submit}>
            <fieldset disabled={loading} className="min-w-0 space-y-4">
              {registering && (
                <>
                  <label className="field">
                    <span className="field-label">
                      Full name <span className="text-subtle">(optional)</span>
                    </span>
                    <input name="full_name" className="input" autoComplete="name" maxLength={120} />
                  </label>
                  <label className="field">
                    <span className="field-label">Email</span>
                    <input
                      name="email"
                      className="input"
                      type="email"
                      autoComplete="email"
                      required
                      maxLength={254}
                    />
                  </label>
                </>
              )}
              <label className="field">
                <span className="field-label">Username</span>
                <input
                  name="username"
                  autoComplete="username"
                  className="input"
                  required
                  autoCapitalize="none"
                  spellCheck={false}
                  defaultValue={registered}
                  autoFocus={!registered && !registering}
                  {...(registering
                    ? {
                        minLength: 3,
                        maxLength: 50,
                        pattern: "[a-zA-Z0-9_.\\-]+",
                        title: "Use 3–50 letters, numbers, periods, underscores or hyphens.",
                      }
                    : {})}
                />
              </label>
              <div className="field">
                <label className="field-label" htmlFor="password">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="password"
                    name="password"
                    className="input pr-12"
                    type={visible ? "text" : "password"}
                    autoComplete={registering ? "new-password" : "current-password"}
                    autoFocus={!!registered}
                    required
                    minLength={registering ? 8 : undefined}
                    maxLength={registering ? 128 : 1024}
                    aria-describedby={registering ? "pw-note" : undefined}
                  />
                  <button
                    className="absolute inset-y-0 right-0 grid w-11 cursor-pointer place-items-center rounded-control text-muted hover:text-fg"
                    type="button"
                    aria-label={visible ? "Hide password" : "Show password"}
                    onClick={() => setVisible(!visible)}
                  >
                    {visible ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
                {registering && (
                  <span id="pw-note" className="text-xs text-muted">
                    Use at least 8 characters.
                  </span>
                )}
              </div>
              {registering && (
                <label className="field">
                  <span className="field-label">Confirm password</span>
                  <input
                    id="confirm"
                    name="confirm"
                    className="input"
                    type="password"
                    autoComplete="new-password"
                    required
                    maxLength={128}
                  />
                </label>
              )}
              <ApiErrorBox error={error} />
              <button className="btn-primary mt-1 w-full" disabled={loading} type="submit">
                {loading && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
                {registering
                  ? loading
                    ? "Creating account…"
                    : "Create account"
                  : loading
                    ? "Signing in…"
                    : "Sign in"}
              </button>
            </fieldset>
          </form>
          <p className="mt-6 text-center text-muted">
            {registering ? "Already registered?" : "New to the range?"}{" "}
            <Link className="link" to={registering ? "/login" : "/register"}>
              {registering ? "Sign in" : "Create account"}
            </Link>
          </p>
        </div>
      </main>
      <aside className="auth-figure" aria-label="Sample lab">
        <figure>
          <img
            src="/ospf-lab.svg"
            width="720"
            height="474"
            alt="Two hosts connected by a triangle of three routers, with a sensor on the east network."
          />
          <figcaption>
            <span className="text-sm text-accent">Sample lab</span>
            <h2 className="mb-2 mt-1 text-2xl font-semibold tracking-tight">OSPF routing</h2>
            <p className="max-w-sm text-muted">
              Restore the route between two hosts, then check which paths the routers learned.
            </p>
          </figcaption>
        </figure>
      </aside>
    </div>
  );
}
