"use client";

import { ChangePasswordForm } from "@/components/auth/ChangePasswordForm";
import { ProtectedShell } from "@/components/auth/ProtectedShell";

export default function TrocarSenhaPage() {
  return (
    <ProtectedShell>
      {() => <ChangePasswordForm />}
    </ProtectedShell>
  );
}
