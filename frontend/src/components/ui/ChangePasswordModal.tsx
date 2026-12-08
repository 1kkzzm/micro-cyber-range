import { KeyRound, X } from "lucide-react";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useChangePassword } from "../../api/hooks";
import { useAuth } from "../../store/auth";
import ApiErrorBox from "../ApiErrorBox";

const FOCUSABLE =
  'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])';

export default function ChangePasswordModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  if (!open) return null;
  return <ChangePasswordDialog onClose={onClose} />;
}

function ChangePasswordDialog({ onClose }: { onClose: () => void }) {
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const currentRef = useRef<HTMLInputElement>(null);
  const closeTimerRef = useRef<number | null>(null);
  const mutation = useChangePassword();
  const onCloseRef = useRef(onClose);
  const pendingRef = useRef(mutation.isPending);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    pendingRef.current = mutation.isPending;
  }, [mutation.isPending]);

  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    currentRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (!pendingRef.current) {
          event.preventDefault();
          onCloseRef.current();
        }
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const nodes = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (nodes.length === 0) {
        event.preventDefault();
        panelRef.current.focus();
        return;
      }
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      if (!panelRef.current.contains(document.activeElement)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
        return;
      }
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
        closeTimerRef.current = null;
      }
      previous?.focus?.();
    };
  }, []);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setLocalError(null);
    if (newPassword.length < 8) {
      setLocalError("New password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setLocalError("New password confirmation does not match.");
      return;
    }
    mutation.mutate(
      { current_password: currentPassword, new_password: newPassword },
      {
        onSuccess: (token) => {
          useAuth.getState().setAccessToken(token.access_token);
          setDone(true);
          setCurrentPassword("");
          setNewPassword("");
          setConfirmPassword("");
          closeTimerRef.current = window.setTimeout(() => onCloseRef.current(), 900);
        },
      },
    );
  };

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/80 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !mutation.isPending) onClose();
      }}
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="card w-full max-w-md space-y-4 border-line-strong bg-surface shadow-[var(--shadow-pop)] outline-none"
      >
        <div className="flex items-center justify-between gap-3">
          <h2 id={titleId} className="panel-title">
            <KeyRound size={16} aria-hidden="true" /> Change password
          </h2>
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label="Close change password dialog"
            disabled={mutation.isPending}
            onClick={onClose}
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <form className="space-y-3" onSubmit={submit}>
          <label className="field">
            <span className="field-label">Current password</span>
            <input
              ref={currentRef}
              type="password"
              autoComplete="current-password"
              className="input"
              required
              disabled={mutation.isPending || done}
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
            />
          </label>
          <label className="field">
            <span className="field-label">New password (min 8 chars)</span>
            <input
              type="password"
              autoComplete="new-password"
              className="input"
              required
              minLength={8}
              maxLength={128}
              disabled={mutation.isPending || done}
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
            />
          </label>
          <label className="field">
            <span className="field-label">Confirm new password</span>
            <input
              type="password"
              autoComplete="new-password"
              className="input"
              required
              minLength={8}
              maxLength={128}
              disabled={mutation.isPending || done}
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
            />
          </label>

          {localError && <div role="alert" className="notice notice-bad">{localError}</div>}
          <ApiErrorBox error={mutation.error} />
          {done && <div role="status" className="notice notice-ok">Password updated. Session rotated cleanly.</div>}

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              className="btn-ghost"
              disabled={mutation.isPending}
              onClick={onClose}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn-primary"
              disabled={mutation.isPending || done}
            >
              {mutation.isPending ? "Updating…" : "Update password"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}
