import type { Metadata } from "next";
import { PublicOnlyShell } from "@/components/auth/PublicOnlyShell";
import { RegisterForm } from "@/components/auth/RegisterForm";

export const metadata: Metadata = {
  title: "Criar conta — Training System",
};

export default function CadastroPage() {
  return (
    <PublicOnlyShell>
      <RegisterForm />
    </PublicOnlyShell>
  );
}
