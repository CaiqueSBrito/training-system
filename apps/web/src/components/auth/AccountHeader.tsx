"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { apiClient } from "@/api/client";
import { clearCsrfToken } from "@/api/csrf";

interface AccountHeaderProps {
  email: string;
}

const MSG_ERRO_SAIR =
  "Não foi possível encerrar a sessão. Sua sessão continua aberta; tente novamente.";

export function AccountHeader({ email }: AccountHeaderProps) {
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);

  async function handleLogout() {
    setLogoutError(null);
    setSigningOut(true);
    try {
      const { response } = await apiClient.POST("/auth/logout");
      if (response.ok || response.status === 401) {
        clearCsrfToken();
        router.replace("/entrar");
        return;
      }
      setLogoutError(MSG_ERRO_SAIR);
    } catch {
      setLogoutError(MSG_ERRO_SAIR);
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <header className="app-header">
      <div className="app-header-inner">
        <Link href="/documentos" className="app-brand">
          Training System
        </Link>

        <nav aria-label="Navegação principal" className="app-nav">
          <Link href="/documentos">Documentos</Link>
          <Link href="/conta/senha">Trocar senha</Link>
        </nav>

        <div className="app-user">
          <span className="app-user-email">{email}</span>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleLogout}
            disabled={signingOut}
          >
            {signingOut ? "Saindo..." : "Sair"}
          </button>
        </div>
      </div>

      {logoutError ? (
        <div className="app-header-inner">
          <div role="alert" className="alert">
            {logoutError}
          </div>
        </div>
      ) : null}
    </header>
  );
}
