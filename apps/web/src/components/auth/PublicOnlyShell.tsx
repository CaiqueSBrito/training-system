"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { apiClient } from "@/api/client";

export function PublicOnlyShell({ children }: { children: ReactNode }) {
  const router = useRouter();

  useEffect(() => {
    let active = true;
    async function checkAlreadyAuthenticated() {
      try {
        const { response } = await apiClient.GET("/users/me", {
          cache: "no-store",
        });
        if (active && response.ok) {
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
  }, [router]);

  return (
    <main id="conteudo-principal" className="auth-shell">
      {children}
    </main>
  );
}
