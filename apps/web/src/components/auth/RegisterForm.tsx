"use client";

import { AppRouterContext } from "next/dist/shared/lib/app-router-context.shared-runtime";
import Link from "next/link";
import { useContext, useState, type FormEvent } from "react";
import { apiClient, readErrorDetail } from "@/api/client";

const MIN_PASSWORD_LENGTH = 12;
const MSG_MUITAS_TENTATIVAS = "Muitas tentativas. Tente novamente mais tarde.";
const MSG_INDISPONIVEL = "Serviço temporariamente indisponível. Tente novamente em instantes.";

export function RegisterForm() {
  const router = useContext(AppRouterContext);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setError("Informe um endereço de e-mail válido.");
      return;
    }

    if (password.length < MIN_PASSWORD_LENGTH) {
      setError(`A senha deve ter pelo menos ${MIN_PASSWORD_LENGTH} caracteres.`);
      return;
    }

    if (password !== confirmPassword) {
      setError("As senhas não coincidem.");
      return;
    }

    setSubmitting(true);
    try {
      const { error: apiError, response } = await apiClient.POST("/auth/register", {
        body: {
          email: trimmedEmail,
          password,
          is_active: true,
          is_superuser: false,
          is_verified: false,
        },
      });

      if (response.status === 201 || response.ok) {
        if (router) {
          router.replace("/entrar?cadastrado=1");
        } else {
          window.location.assign("/entrar?cadastrado=1");
        }
        return;
      }

      if (response.status === 429) {
        setError(MSG_MUITAS_TENTATIVAS);
        return;
      }

      if (response.status === 400 || response.status === 422) {
        const detail = readErrorDetail(apiError);
        if (detail.code === "REGISTER_INVALID_PASSWORD") {
          setError(detail.reason ?? `A senha deve ter pelo menos ${MIN_PASSWORD_LENGTH} caracteres.`);
          return;
        }
        if (detail.code === "REGISTER_USER_ALREADY_EXISTS") {
          setError("Não foi possível concluir o cadastro com este e-mail.");
          return;
        }
        setError("Não foi possível concluir o cadastro. Verifique os dados informados.");
        return;
      }

      setError(MSG_INDISPONIVEL);
    } catch {
      setError(MSG_INDISPONIVEL);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="card">
      <h1>Criar conta</h1>
      <p className="subtitle">Cadastre seu e-mail e escolha uma senha segura.</p>

      <form onSubmit={handleSubmit} noValidate className="form-stack">
        {error ? (
          <div role="alert" className="alert">
            {error}
          </div>
        ) : null}

        <div className="field">
          <label htmlFor="register-email">E-mail</label>
          <input
            id="register-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={submitting}
          />
        </div>

        <div className="field">
          <label htmlFor="register-password">Senha</label>
          <input
            id="register-password"
            name="password"
            type="password"
            autoComplete="new-password"
            aria-describedby="register-password-hint"
            required
            minLength={MIN_PASSWORD_LENGTH}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={submitting}
          />
          <p id="register-password-hint" className="field-hint">
            Mínimo de {MIN_PASSWORD_LENGTH} caracteres.
          </p>
        </div>

        <div className="field">
          <label htmlFor="register-confirm-password">Confirmar senha</label>
          <input
            id="register-confirm-password"
            name="confirmPassword"
            type="password"
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            disabled={submitting}
          />
        </div>

        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Criando conta..." : "Criar conta"}
        </button>
      </form>

      <p className="auth-footer">
        Já tem conta? <Link href="/entrar">Entrar</Link>
      </p>
    </div>
  );
}
