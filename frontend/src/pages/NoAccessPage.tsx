import type { User } from "../api/auth";

interface Props {
  user: User;
}

/** Shown when the signed-in person can't open any module yet. */
export function NoAccessPage({ user }: Props) {
  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Welcome, {user.display_name}</h1>
      </div>
      <p className="page__lede">You don't have access to any module yet. Ask an administrator.</p>
    </div>
  );
}
