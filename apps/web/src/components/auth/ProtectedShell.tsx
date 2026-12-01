"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { apiClient } from "@/api/client";
import { clearCsrfToken } from "@/api/csrf";
import type { components } from "@/api/schema";
import { AccountHeader } from "./AccountHeader";

type UserRead = components["schemas"]["UserRead"];

interface ProtectedShellProps {
  children: (user: UserRead) => ReactNode;
}

export function ProtectedShell({ children }: ProtectedShellProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<UserRead | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let active = true;

    async function loadSession() {
      try {
        const { data, response } = await apiClient.GET("/users/me", {
          cache: "no-store",
        });
        if (!active) {
          return;
        }
        if (response.ok && data) {
          setUser(data);
          setChecking(false);
          return;
        }
      } catch {
        // Falha de rede ou sessão ausente redireciona para /entrar.
      }
      if (active) {
        clearCsrfToken();
        const proximo = pathname ? `?proximo=${encodeURIComponent(pathname)}` : "";
        router.replace(`/entrar${proximo}`);
      }
    }

    void loadSession();
    return () => {
      active = false;
    };
  }, [pathname, router]);

  if (checking || !user) {
    return (
      <main id="conteudo-principal" className="app-main">
        <p role="status">Verificando sessão...</p>
      </main>
    );
  }

  return (
    <>
      <AccountHeader email={user.email} />
      <main id="conteudo-principal" className="app-main">
        {children(user)}
      </main>
    </>
  );
}
