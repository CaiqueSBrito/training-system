"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, type ReactNode } from "react";
import { apiClient, ensureCsrfToken } from "@/api/client";

function PublicSessionRedirect() {
  const router = useRouter();
  const searchParams = useSearchParams();

  useEffect(() => {
    // Se o usuário chegou aqui por sessão expirada ou pedido explícito de reautenticação,
    // nunca redireciona de volta para a área protegida (evita loop).
    if (
      searchParams.get("sessao_expirada") === "1" ||
      searchParams.get("reautenticar") === "1"
    ) {
      return;
    }

    let active = true;
    async function checkAlreadyAuthenticated() {
      try {
        const { response } = await apiClient.GET("/users/me", {
          cache: "no-store",
        });
        if (!active || !response.ok) {
          return;
        }
        // Só redireciona se também houver CSRF disponível ou recuperável.
        const token = await ensureCsrfToken();
        if (active && token) {
          router.replace("/documentos");
        }
      } catch {
        // Sem sessão ou rede indisponível: permanece na tela pública.
      }
    }
    void checkAlreadyAuthenticated();
    return () => {
      active = false;
    };
  }, [router, searchParams]);

  return null;
}

export function PublicOnlyShell({ children }: { children: ReactNode }) {
  return (
    <main id="conteudo-principal" className="auth-shell">
      <Suspense fallback={null}>
        <PublicSessionRedirect />
      </Suspense>
      {children}
    </main>
  );
}
