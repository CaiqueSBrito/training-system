import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginForm } from "@/components/auth/LoginForm";
import { PublicOnlyShell } from "@/components/auth/PublicOnlyShell";

export const metadata: Metadata = {
  title: "Entrar — Training System",
};

export default function EntrarPage() {
  return (
    <PublicOnlyShell>
      <Suspense fallback={<p role="status">Carregando...</p>}>
        <LoginForm />
      </Suspense>
    </PublicOnlyShell>
  );
}
