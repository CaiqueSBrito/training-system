"use client";

import { ProtectedShell } from "@/components/auth/ProtectedShell";

export default function DocumentosPage() {
  return (
    <ProtectedShell>
      {() => (
        <section aria-labelledby="titulo-documentos">
          <h1 id="titulo-documentos">Documentos</h1>
          <p className="subtitle">
            O envio e o acompanhamento de documentos serão disponibilizados na próxima etapa.
          </p>
        </section>
      )}
    </ProtectedShell>
  );
}
