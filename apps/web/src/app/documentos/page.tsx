"use client";

import { ProtectedShell } from "@/components/auth/ProtectedShell";
import { DocumentsPanel } from "@/components/documents/DocumentsPanel";

export default function DocumentosPage() {
  return (
    <ProtectedShell>
      {() => <DocumentsPanel />}
    </ProtectedShell>
  );
}
