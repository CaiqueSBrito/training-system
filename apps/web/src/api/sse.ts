import type { components } from "./schema";

type ChatResponse = components["schemas"]["ChatResponse"];

export interface ChatProgressEvent {
  stage: string;
  label: string;
  sequence: number;
  seconds: number;
}

export interface ChatStreamResult {
  finalResponse: ChatResponse;
  progressEvents: ChatProgressEvent[];
}

function createAbortError(): Error {
  const err = new Error("Leitura SSE cancelada.");
  err.name = "AbortError";
  return err;
}

function parseSseFrame(rawFrame: string): { event: string; data: string } | null {
  const lines = rawFrame.split("\n");
  let eventName = "";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      const value = line.slice(5);
      dataLines.push(value.startsWith(" ") ? value.slice(1) : value);
    }
  }

  if (!eventName || dataLines.length === 0) {
    return null;
  }
  return { event: eventName, data: dataLines.join("\n") };
}

export async function readChatSseStream(
  response: Response,
  onProgress: (event: ChatProgressEvent) => void,
  signal?: AbortSignal,
): Promise<ChatStreamResult> {
  if (signal?.aborted) {
    throw createAbortError();
  }
  if (!response.body) {
    throw new Error("Conexão interrompida antes do final da resposta.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  const progressEvents: ChatProgressEvent[] = [];
  let finalResponse: ChatResponse | null = null;
  let readerDone = false;

  const cancelReaderSafely = async () => {
    if (readerDone) {
      return;
    }
    readerDone = true;
    try {
      await reader.cancel();
    } catch {
      // Ignora erro de transporte ao encerrar leitor já concluído ou abortado.
    }
  };

  const onAbort = () => {
    void cancelReaderSafely();
  };
  signal?.addEventListener("abort", onAbort, { once: true });

  const processFrames = (flushAll: boolean) => {
    const normalized = buffer.replace(/\r\n/g, "\n");
    const parts = normalized.split("\n\n");
    const remainder = flushAll ? "" : (parts.pop() ?? "");
    buffer = remainder;

    for (const rawFrame of parts) {
      if (finalResponse !== null) {
        return;
      }
      const parsed = parseSseFrame(rawFrame);
      if (!parsed) {
        continue;
      }
      if (parsed.event === "progress") {
        const payload = JSON.parse(parsed.data) as ChatProgressEvent;
        progressEvents.push(payload);
        onProgress(payload);
      } else if (parsed.event === "final") {
        // F3: o primeiro evento final válido encerra o turno imediatamente, sem esperar EOF.
        finalResponse = JSON.parse(parsed.data) as ChatResponse;
        return;
      }
    }
  };

  try {
    while (finalResponse === null) {
      if (signal?.aborted) {
        throw createAbortError();
      }
      const { value, done } = await reader.read();
      if (done) {
        readerDone = true;
        buffer += decoder.decode();
        processFrames(true);
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      processFrames(false);
      if (finalResponse !== null) {
        await cancelReaderSafely();
        break;
      }
    }
  } catch (err) {
    if (finalResponse !== null) {
      return { finalResponse, progressEvents };
    }
    if (signal?.aborted) {
      throw createAbortError();
    }
    await cancelReaderSafely();
    throw err;
  } finally {
    signal?.removeEventListener("abort", onAbort);
    if (!readerDone) {
      await cancelReaderSafely();
    }
    reader.releaseLock();
  }

  if (signal?.aborted && finalResponse === null) {
    throw createAbortError();
  }

  if (!finalResponse) {
    throw new Error("Conexão interrompida antes do final da resposta.");
  }

  return { finalResponse, progressEvents };
}
