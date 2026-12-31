import { type FormEvent, useState } from "react";
import type { Words } from "./i18n";

interface Props {
  t: Words;
  busy: boolean;
  onSignIn: (email: string, password: string) => void;
}

export function SignIn({ t, busy, onSignIn }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    onSignIn(email.trim(), password);
  }

  return (
    <form className="card sign-in" onSubmit={submit}>
      <h1>{t.signIn}</h1>
      <p className="note">{t.signInNote}</p>
      <div className="field">
        <label htmlFor="email">{t.email}</label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          required
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
      </div>
      <div className="field">
        <label htmlFor="password">{t.password}</label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          required
          maxLength={200}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
      </div>
      <div className="actions">
        <button type="submit" disabled={busy}>
          {t.signIn}
        </button>
      </div>
    </form>
  );
}
