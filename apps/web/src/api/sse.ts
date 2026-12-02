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
): Promise<ChatStreamResult> {
  if (!response.body) {
    throw new Error("Conexão interrompida antes do final da resposta.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  const progressEvents: ChatProgressEvent[] = [];
  let finalResponse: ChatResponse | null = null;

  const processFrames = (flushAll: boolean) => {
    const normalized = buffer.replace(/\r\n/g, "\n");
    const parts = normalized.split("\n\n");
    const remainder = flushAll ? "" : (parts.pop() ?? "");
    buffer = remainder;

    for (const rawFrame of parts) {
      const parsed = parseSseFrame(rawFrame);
      if (!parsed) {
        continue;
      }
      if (parsed.event === "progress") {
        const payload = JSON.parse(parsed.data) as ChatProgressEvent;
        progressEvents.push(payload);
        onProgress(payload);
      } else if (parsed.event === "final") {
        finalResponse = JSON.parse(parsed.data) as ChatResponse;
      }
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        processFrames(true);
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      processFrames(false);
    }
  } finally {
    reader.releaseLock();
  }

  if (!finalResponse) {
    throw new Error("Conexão interrompida antes do final da resposta.");
  }

  return { finalResponse, progressEvents };
}
