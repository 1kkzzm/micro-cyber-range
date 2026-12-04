import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../../api/client";
import { qk, useUsers } from "../../api/hooks";
import type { Role } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import TablePagination from "../../components/TablePagination";

/** Quản lý user — backend đã hoàn chỉnh (users.py), trang này dùng được ngay. */
export default function UsersPage() {
  const [offset, setOffset] = useState(0);
  const users = useUsers(offset);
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
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Users</h1>
      <form onSubmit={submit} className="card grid grid-cols-5 gap-2">
        <input className="input" placeholder="username" value={form.username}
          onChange={(e) => setForm({ ...form, username: e.target.value })} />
        <input className="input" placeholder="email" value={form.email}
          onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <input className="input" placeholder="password" type="password" value={form.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <select className="input" value={form.role}
          onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
          <option value="student">student</option>
          <option value="instructor">instructor</option>
          <option value="admin">admin</option>
        </select>
        <button className="btn-primary justify-center" disabled={create.isPending}>Thêm</button>
      </form>
      <ApiErrorBox error={users.error ?? create.error} />
      {users.data?.total === 0 && <p>Chưa có tài khoản.</p>}
      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-400">
            <tr><th className="py-2">Username</th><th>Email</th><th>Role</th><th>Active</th></tr>
          </thead>
          <tbody>
            {users.data?.items.map((u) => (
              <tr key={u.id} className="border-t border-slate-800">
                <td className="py-2">{u.username}</td>
                <td>{u.email}</td>
                <td>{u.role}</td>
                <td>{u.is_active ? "✔" : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TablePagination data={users.data} offset={offset} onChange={setOffset} pending={users.isPending} />
    </div>
  );
}
