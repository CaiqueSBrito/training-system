"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { apiClient } from "@/api/client";

export default function HomePage() {
  const router = useRouter();

  useEffect(() => {
    let active = true;
    async function redirectBySession() {
      try {
        const { response } = await apiClient.GET("/users/me", {
          cache: "no-store",
        });
        if (!active) {
          return;
        }
        router.replace(response.ok ? "/documentos" : "/entrar");
      } catch {
        if (active) {
          router.replace("/entrar");
        }
      }
    }
    void redirectBySession();
    return () => {
      active = false;
    };
  }, [router]);

  return (
    <main id="conteudo-principal" className="auth-shell">
      <p role="status">Carregando...</p>
    </main>
  );
}
