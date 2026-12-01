"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { apiClient, sanitizeNextPath } from "@/api/client";
import { setCsrfToken } from "@/api/csrf";

const MSG_CREDENCIAIS_INVALIDAS = "E-mail ou senha inválidos.";
const MSG_MUITAS_TENTATIVAS = "Muitas tentativas. Tente novamente mais tarde.";
const MSG_INDISPONIVEL = "Serviço temporariamente indisponível. Tente novamente em instantes.";

function extractCsrfToken(data: unknown): string | null {
  if (typeof data !== "object" || data === null || !("csrf_token" in data)) {
    return null;
  }
  const value = (data as { csrf_token: unknown }).csrf_token;
  return typeof value === "string" && value.length > 0 ? value : null;
}

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const notice =
    searchParams.get("cadastrado") === "1"
      ? "Conta criada com sucesso. Faça login para continuar."
      : searchParams.get("senha_alterada") === "1"
        ? "Senha alterada com sucesso. Entre novamente com a nova senha."
        : searchParams.get("sessao_expirada") === "1"
          ? "Sua sessão expirou ou precisa ser renovada. Entre novamente."
          : null;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setError("Informe e-mail e senha.");
      return;
    }

    setSubmitting(true);
    try {
      const { data, response } = await apiClient.POST("/auth/login", {
        body: {
          username: trimmedEmail,
          password,
          scope: "",
        },
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
        },
        bodySerializer(body) {
          const params = new URLSearchParams();
          params.set("username", body.username);
          params.set("password", body.password);
          return params;
        },
      });

      if (response.ok) {
        const token = extractCsrfToken(data);
        if (!token) {
          setError(MSG_INDISPONIVEL);
          return;
        }
        setCsrfToken(token);
        const destino = sanitizeNextPath(searchParams.get("proximo"));
        router.replace(destino);
        return;
      }

      if (response.status === 429) {
        setError(MSG_MUITAS_TENTATIVAS);
        return;
      }

      if (response.status === 400 || response.status === 401 || response.status === 422) {
        setError(MSG_CREDENCIAIS_INVALIDAS);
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
      <h1>Entrar</h1>
      <p className="subtitle">Acesse sua conta para gerenciar documentos e estudar.</p>

      {notice ? (
        <div role="status" className="notice">
          {notice}
        </div>
      ) : null}

      <form onSubmit={handleSubmit} noValidate className="form-stack">
        {error ? (
          <div role="alert" className="alert">
            {error}
          </div>
        ) : null}

        <div className="field">
          <label htmlFor="login-email">E-mail</label>
          <input
            id="login-email"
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
          <label htmlFor="login-password">Senha</label>
          <input
            id="login-password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={submitting}
          />
        </div>

        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Entrando..." : "Entrar"}
        </button>
      </form>

      <p className="auth-footer">
        Ainda não tem conta? <Link href="/cadastro">Criar conta</Link>
      </p>
    </div>
  );
}
