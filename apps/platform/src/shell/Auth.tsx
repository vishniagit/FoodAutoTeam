import { useEffect, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { Button, Input, NavIcon } from "../ui/primitives";
import { ApiError, getMe, result, sessionKey } from "./model";

export function Auth({
  mode,
  onDone,
  expired = false,
}: {
  mode: "login" | "setup" | "password";
  onDone: () => void;
  expired?: boolean;
}) {
  const client = useQueryClient();
  // Invite secrets stay in memory, never in query keys, storage or logs.
  const [token] = useState(() => {
    const value =
      new URLSearchParams(location.hash.slice(1)).get("setup") || "";
    return value;
  });
  useEffect(() => {
    if (token)
      history.replaceState(
        history.state,
        "",
        location.pathname + location.search,
      );
  }, [token]);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    setPending(true);
    setError("");
    try {
      const password = String(fields.get("password"));
      if (mode === "login")
        await result(
          api.POST("/auth/local/login", {
            body: { login: String(fields.get("login")), password },
          }),
        );
      else if (mode === "setup")
        await result(
          api.POST("/v3/auth/accept-invite", { body: { token, password } }),
        );
      else
        await result(
          api.POST("/v3/auth/password", {
            body: {
              old_password: String(fields.get("old_password")),
              password,
            },
          }),
        );
      form.reset();
      client.clear();
      await client.fetchQuery({ queryKey: sessionKey, queryFn: getMe });
      if (mode === "password") toast.success(s.passwordSaved);
      onDone();
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.status === 429
            ? s.rateLimit
            : mode === "login"
              ? s.wrongCredentials
              : s.invalidCredentials
          : s.networkError,
      );
    } finally {
      setPending(false);
    }
  }
  return (
    <main className="auth-page" id="content">
      <form className="auth-card" onSubmit={(event) => void submit(event)}>
        <div className="brand">
          <span className="brand-symbol">
            <NavIcon id="brand" size={32} />
          </span>
          <strong>{s.brand}</strong>
        </div>
        <h1>
          {mode === "login"
            ? s.loginTitle
            : mode === "setup"
              ? s.setupTitle
              : s.passwordTitle}
        </h1>
        <p className="muted">{mode === "setup" ? s.setupHint : s.loginHint}</p>
        {expired && <p role="status">{s.sessionExpired}</p>}
        {mode === "login" && (
          <Input
            name="login"
            label={s.username}
            autoComplete="username"
            required
            maxLength={80}
            autoFocus
          />
        )}
        {mode === "password" && (
          <Input
            name="old_password"
            label={s.oldPassword}
            type="password"
            autoComplete="current-password"
            required
            maxLength={256}
          />
        )}
        <Input
          name="password"
          label={mode === "login" ? s.password : s.newPassword}
          hint={mode !== "login" ? s.passwordHint : undefined}
          type="password"
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          required
          minLength={mode === "login" ? 1 : 12}
          maxLength={256}
        />
        {mode === "setup" && !token && <p role="alert">{s.invalidSetup}</p>}
        {error && <p role="alert">{error}</p>}
        <Button
          variant="primary"
          type="submit"
          disabled={pending || (mode === "setup" && !token)}
          aria-busy={pending}
        >
          {mode === "login"
            ? s.login
            : mode === "setup"
              ? s.accept
              : s.savePassword}
        </Button>
        {mode === "password" && (
          <Button type="button" onClick={onDone}>
            {s.cancel}
          </Button>
        )}
      </form>
    </main>
  );
}
