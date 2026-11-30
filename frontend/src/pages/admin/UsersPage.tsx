import { useMutation, useQueryClient } from "@tanstack/react-query";
import { UserPlus, Users } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api } from "../../api/client";
import { qk, useUsers } from "../../api/hooks";
import type { Role } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";
import StatusBadge from "../../components/ui/StatusBadge";

/** Quản lý user — backend đã hoàn chỉnh (users.py), trang này dùng được ngay. */
export default function UsersPage() {
  const users = useUsers();
  const qc = useQueryClient();
  const [form, setForm] = useState({ username: "", email: "", password: "", role: "student" as Role });
  const create = useMutation({
    mutationFn: () => api("/users", { method: "POST", body: form }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.users });
      setForm({ username: "", email: "", password: "", role: "student" });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <PageHeader title="Users" description="Create accounts and review who has access to the range." />
      <form onSubmit={submit} className="card space-y-3" aria-label="Add user">
        <h2 className="panel-title"><UserPlus size={16} aria-hidden="true" /> Add user</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[1fr_1.2fr_1fr_10rem_auto] lg:items-end">
          <label className="field"><span className="field-label">Username</span>
            <input className="input" autoComplete="off" value={form.username}
              onChange={(e) => setForm({ ...form, username: e.target.value })} /></label>
          <label className="field"><span className="field-label">Email</span>
            <input className="input" autoComplete="off" value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
          <label className="field"><span className="field-label">Password</span>
            <input className="input" type="password" autoComplete="new-password" value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>
          <label className="field"><span className="field-label">Role</span>
            <select className="input" value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
              <option value="student">student</option>
              <option value="instructor">instructor</option>
              <option value="admin">admin</option>
            </select></label>
          <button className="btn-primary" disabled={create.isPending}>Add</button>
        </div>
      </form>
      <ApiErrorBox error={users.error ?? create.error} />
      {users.isPending && <SkeletonRows rows={4} />}
      {users.data && (
        <div className="card card-flush overflow-x-auto">
          {users.data.items.length === 0 ? (
            <EmptyState icon={Users} title="No users yet">Add the first account with the form above.</EmptyState>
          ) : (
            <table className="data-table">
              <caption className="sr-only">Users</caption>
              <thead>
                <tr><th scope="col">Username</th><th scope="col">Email</th><th scope="col">Role</th><th scope="col">Active</th></tr>
              </thead>
              <tbody>
                {users.data.items.map((u) => (
                  <tr key={u.id}>
                    <td className="font-medium">{u.username}</td>
                    <td className="text-muted">{u.email}</td>
                    <td>{u.role}</td>
                    <td>
                      {u.is_active
                        ? <StatusBadge status="active" tone="ok" />
                        : <StatusBadge status="inactive" tone="neutral" />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}
