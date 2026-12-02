"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { apiClient, readErrorDetail, refreshCsrfToken } from "@/api/client";
import { clearCsrfToken } from "@/api/csrf";

const MIN_PASSWORD_LENGTH = 12;
const MSG_MUITAS_TENTATIVAS = "Muitas tentativas. Tente novamente mais tarde.";
const MSG_INDISPONIVEL = "Serviço temporariamente indisponível. Tente novamente em instantes.";

export function ChangePasswordForm() {
  const router = useRouter();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    if (!currentPassword) {
      setError("Informe sua senha atual.");
      return;
    }

    if (newPassword.length < MIN_PASSWORD_LENGTH) {
      setError(`A nova senha deve ter pelo menos ${MIN_PASSWORD_LENGTH} caracteres.`);
      return;
    }

    if (newPassword !== confirmNewPassword) {
      setError("A confirmação da nova senha não coincide.");
      return;
    }

    setSubmitting(true);
    try {
      const { error: apiError, response } = await apiClient.POST("/auth/change-password", {
        body: {
          current_password: currentPassword,
          new_password: newPassword,
        },
      });

      if (response.status === 204 || response.ok) {
        clearCsrfToken();
        router.replace("/entrar?senha_alterada=1");
        return;
      }

      if (response.status === 401) {
        clearCsrfToken();
        router.replace("/entrar?sessao_expirada=1");
        return;
      }

      if (response.status === 403) {
        await refreshCsrfToken();
        setError("Não foi possível validar a solicitação. Tente novamente.");
        return;
      }

      if (response.status === 429) {
        setError(MSG_MUITAS_TENTATIVAS);
        return;
      }

      if (response.status === 400 || response.status === 422) {
        const detail = readErrorDetail(apiError);
        if (detail.code === "INVALID_CURRENT_PASSWORD") {
          setError("Senha atual incorreta.");
          return;
        }
        if (detail.code === "REGISTER_INVALID_PASSWORD") {
          setError(
            detail.reason ?? `A nova senha deve ter pelo menos ${MIN_PASSWORD_LENGTH} caracteres.`,
          );
          return;
        }
        setError("Não foi possível alterar a senha. Verifique os dados informados.");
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
      <h1>Trocar senha</h1>
      <p className="subtitle">
        Ao alterar sua senha, todas as sessões ativas serão encerradas e você precisará entrar
        novamente.
      </p>

      <form onSubmit={handleSubmit} noValidate className="form-stack">
        {error ? (
          <div role="alert" className="alert">
            {error}
          </div>
        ) : null}

        <div className="field">
          <label htmlFor="current-password">Senha atual</label>
          <input
            id="current-password"
            name="currentPassword"
            type="password"
            autoComplete="current-password"
            required
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            disabled={submitting}
          />
        </div>

        <div className="field">
          <label htmlFor="new-password">Nova senha</label>
          <input
            id="new-password"
            name="newPassword"
            type="password"
            autoComplete="new-password"
            aria-describedby="new-password-hint"
            required
            minLength={MIN_PASSWORD_LENGTH}
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            disabled={submitting}
          />
          <p id="new-password-hint" className="field-hint">
            Mínimo de {MIN_PASSWORD_LENGTH} caracteres.
          </p>
        </div>

        <div className="field">
          <label htmlFor="confirm-new-password">Confirmar nova senha</label>
          <input
            id="confirm-new-password"
            name="confirmNewPassword"
            type="password"
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            value={confirmNewPassword}
            onChange={(e) => setConfirmNewPassword(e.target.value)}
            disabled={submitting}
          />
        </div>

        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Alterando..." : "Alterar senha"}
        </button>
      </form>
    </div>
  );
}
