import { useMutation, useQueryClient } from "@tanstack/react-query";
import { UserPlus, Users } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { api } from "../../api/client";
import { qk, useUsers } from "../../api/hooks";
import type { Role, User } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";
import StatusBadge from "../../components/ui/StatusBadge";
import { useAuth } from "../../store/auth";

const emptyForm = { username: "", full_name: "", email: "", password: "", role: "student" as Role, is_active: true };

export default function UsersPage() {
  const qc = useQueryClient();
  const viewerId = useAuth((s) => s.user?.id);
  const setUser = useAuth((s) => s.setUser);
  const emailInput = useRef<HTMLInputElement>(null);
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<User | null>(null);
  const [form, setForm] = useState(emptyForm);
  const [notice, setNotice] = useState("");
  const users = useUsers(search.trim(), offset);
  const page = users.data;
  const ownAccount = editing !== null && editing.id === viewerId;
  const save = useMutation({
    mutationFn: () => {
      const { username, password, is_active, ...profile } = form;
      if (!editing) return api<User>("/users", { method: "POST", body: { username, password, ...profile } });
      const fields = { ...profile, is_active };
      const body = Object.fromEntries(Object.entries(fields).filter(
        ([field, value]) => value !== editing[field as keyof typeof fields],
      ));
      if (password) body.password = password;
      return api<User>(`/users/${editing.id}`, { method: "PATCH", body });
    },
    onSuccess: async (user) => {
      if (viewerId === user.id) setUser(user);
      setNotice(editing ? `Saved ${user.username}.` : `Created ${user.username}.`);
      if (!editing) {
        setSearch(user.username);
        setOffset(0);
      }
      setEditing(null);
      setForm(emptyForm);
      await Promise.all([
        qc.invalidateQueries({ queryKey: qk.users }),
        qc.invalidateQueries({ queryKey: ["assignment-students"] }),
      ]);
    },
  });

  function edit(user: User) {
    save.reset();
    setNotice("");
    setEditing(user);
    setForm({ username: user.username, email: user.email, full_name: user.full_name, password: "", role: user.role, is_active: user.is_active });
    emailInput.current?.focus();
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (save.isPending) return;
    setNotice("");
    save.mutate();
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <PageHeader title="Users" description="Manage accounts and access to the range." />
      <form onSubmit={submit} className="card space-y-3" aria-labelledby="user-form-title">
        <h2 className="panel-title" id="user-form-title">
          <UserPlus size={16} aria-hidden="true" /> {editing ? `Edit ${editing.username}` : "Add user"}
        </h2>
        <fieldset className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" disabled={save.isPending}>
          {!editing && (
            <label className="field"><span className="field-label">Username</span>
              <input className="input" autoComplete="off" required minLength={3} maxLength={50} value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })} />
            </label>
          )}
          <label className="field"><span className="field-label">Email</span>
            <input ref={emailInput} className="input" type="email" autoComplete="off" required value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </label>
          <label className="field"><span className="field-label">Full name</span>
            <input className="input" autoComplete="off" maxLength={120} value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          </label>
          <label className="field"><span className="field-label">{editing ? "New password (optional)" : "Password"}</span>
            <input className="input" type="password" autoComplete="new-password" required={!editing}
              minLength={8} maxLength={128} value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </label>
          <label className="field"><span className="field-label">Role</span>
            <select className="input" disabled={ownAccount} value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
              <option value="student">student</option>
              <option value="instructor">instructor</option>
              <option value="admin">admin</option>
            </select>
          </label>
          {editing && (
            <label className="check self-end">
              <input type="checkbox" checked={form.is_active} disabled={ownAccount}
                onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
              <span>Account active</span>
            </label>
          )}
        </fieldset>
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-primary" disabled={save.isPending}>{editing ? "Save changes" : "Add"}</button>
          {editing && (
            <button type="button" className="btn-ghost" disabled={save.isPending} onClick={() => {
              save.reset();
              setEditing(null);
              setForm(emptyForm);
            }}>Cancel</button>
          )}
          {notice && <p role="status" className="text-sm text-muted">{notice}</p>}
        </div>
        <ApiErrorBox error={save.error} />
      </form>
      <label className="field max-w-sm"><span className="field-label">Search by username or email</span>
        <input type="search" className="input" value={search} onChange={(e) => {
          setSearch(e.target.value);
          setOffset(0);
        }} />
      </label>
      <ApiErrorBox error={users.error} />
      {users.isPending && <SkeletonRows rows={4} />}
      {page && (
        <div className="card card-flush overflow-x-auto">
          {page.items.length === 0 ? (
            <EmptyState icon={Users} title={search.trim() ? "No matching users" : "No users yet"} />
          ) : (
            <table className="data-table">
              <caption className="sr-only">Users</caption>
              <thead>
                <tr><th scope="col">Username</th><th scope="col" className="hidden md:table-cell">Email</th><th scope="col">Role</th><th scope="col">Status</th><th scope="col">Actions</th></tr>
              </thead>
              <tbody>
                {page.items.map((u) => (
                  <tr key={u.id}>
                    <td className="whitespace-normal break-all font-medium">
                      {u.username}
                      {u.full_name && <p className="break-normal text-xs font-normal text-muted">{u.full_name}</p>}
                      <p className="text-xs font-normal text-muted md:hidden">{u.email}</p>
                    </td>
                    <td className="hidden text-muted md:table-cell">{u.email}</td>
                    <td>{u.role}</td>
                    <td>
                      {u.is_active
                        ? <StatusBadge status="active" tone="ok" />
                        : <StatusBadge status="inactive" tone="neutral" />}
                    </td>
                    <td><button type="button" className="btn-ghost btn-sm" aria-label={`Edit ${u.username}`}
                      disabled={save.isPending} onClick={() => edit(u)}>Edit</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {page.total > page.limit && (
            <nav className="flex flex-wrap items-center justify-between gap-2 px-4 py-3" aria-label="User pages">
              <span className="text-sm text-muted">{offset + 1}–{Math.min(offset + page.limit, page.total)} of {page.total}</span>
              <div className="flex gap-2">
                <button className="btn-ghost btn-sm" disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - page.limit))}>Previous</button>
                <button className="btn-ghost btn-sm" disabled={offset + page.limit >= page.total}
                  onClick={() => setOffset(offset + page.limit)}>Next</button>
              </div>
            </nav>
          )}
        </div>
      )}
    </div>
  );
}
