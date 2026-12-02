import type { components } from "./schema";

type EstadoPedido = components["schemas"]["EstadoPedido"];
type MotivoPedido = components["schemas"]["MotivoPedido"];
type MotivoRecusaEnvio = components["schemas"]["MotivoRecusaEnvio"];

export const MAX_DOCUMENT_BYTES = 20 * 1024 * 1024; // 20 MiB

export const ACCEPTED_DOCUMENT_EXTENSIONS = [".pdf", ".docx", ".md", ".markdown"] as const;

const DOCUMENT_STATE_LABELS: Record<EstadoPedido, string> = {
  pendente: "Pendente",
  processando: "Processando",
  pronto: "Pronto",
  recusado: "Recusado",
  falhou: "Falhou",
};

const DOCUMENT_REASON_LABELS: Record<MotivoPedido, string> = {
  formato_nao_suportado: "Formato de arquivo não suportado. Envie PDF, DOCX ou Markdown.",
  arquivo_vazio: "O arquivo está vazio e não pôde ser processado.",
  pacote_excede_limites: "O arquivo DOCX excede os limites de segurança para descompressão.",
  arquivo_invalido: "O arquivo está corrompido ou não pôde ser lido.",
  documento_sem_texto: "Não foi encontrado texto aproveitável no documento.",
  conteudo_nao_suportado: "O conteúdo do documento excede os limites de leitura suportados.",
  injecao_detectada:
    "O documento foi recusado por conter instruções incompatíveis com o uso seguro.",
  indisponibilidade_temporaria:
    "O processamento falhou por indisponibilidade temporária. Tente enviar novamente.",
  erro_interno: "Ocorreu um erro interno ao processar o documento. Tente enviar novamente.",
};

const UPLOAD_REFUSAL_LABELS: Record<MotivoRecusaEnvio, string> = {
  tamanho_excedido: "O arquivo excede o limite de 20 MiB.",
  formato_nao_suportado: "Formato de arquivo não suportado. Envie PDF, DOCX ou Markdown.",
  arquivo_vazio: "O arquivo está vazio e não pôde ser enviado.",
  pacote_excede_limites: "O arquivo DOCX excede os limites de segurança.",
  nome_arquivo_invalido: "O nome do arquivo não é válido.",
  limite_de_envios: "Limite de envios por hora atingido. Tente novamente mais tarde.",
  ingestoes_simultaneas:
    "Você já tem documentos em processamento. Aguarde a conclusão antes de enviar outro.",
};

export function hasAcceptedExtension(filename: string): boolean {
  const lower = filename.trim().toLowerCase();
  return ACCEPTED_DOCUMENT_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export function validateDocumentFile(file: File): string | null {
  if (!hasAcceptedExtension(file.name)) {
    return "Formato não aceito. Envie um arquivo PDF, DOCX ou Markdown (.pdf, .docx, .md).";
  }
  if (file.size === 0) {
    return "O arquivo está vazio e não pode ser enviado.";
  }
  if (file.size > MAX_DOCUMENT_BYTES) {
    return "O arquivo excede o limite de 20 MiB.";
  }
  return null;
}

export function formatDocumentState(estado: EstadoPedido): string {
  return DOCUMENT_STATE_LABELS[estado] ?? estado;
}

export function formatDocumentReason(reason: MotivoPedido | null | undefined): string {
  if (!reason) {
    return "";
  }
  return (
    DOCUMENT_REASON_LABELS[reason] ??
    "Não foi possível concluir o processamento deste documento. Tente enviar novamente."
  );
}

export function formatUploadRefusalReason(
  reason: MotivoRecusaEnvio | string | null | undefined,
): string {
  if (!reason) {
    return "Não foi possível enviar o documento.";
  }
  if (reason in UPLOAD_REFUSAL_LABELS) {
    return UPLOAD_REFUSAL_LABELS[reason as MotivoRecusaEnvio];
  }
  return "Não foi possível enviar o documento.";
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KiB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}
