"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { apiClient } from "@/api/client";
import { clearCsrfToken } from "@/api/csrf";

interface AccountHeaderProps {
  email: string;
}

export function AccountHeader({ email }: AccountHeaderProps) {
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);

  async function handleLogout() {
    setSigningOut(true);
    try {
      const { response } = await apiClient.POST("/auth/logout");
      clearCsrfToken();
      if (response.status === 403) {
        router.replace("/entrar?sessao_expirada=1");
        return;
      }
      router.replace("/entrar");
    } catch {
      clearCsrfToken();
      router.replace("/entrar");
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
    </header>
  );
}
