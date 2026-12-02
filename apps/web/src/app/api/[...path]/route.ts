import http from "node:http";
import https from "node:https";
import { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const DEFAULT_MAX_BODY_BYTES = 21 * 1024 * 1024; // 21 MiB (acima dos 20 MiB de documento)

const HOP_BY_HOP_HEADERS = new Set([
  "connection",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
]);

const STRIPPED_CLIENT_HEADERS = new Set([
  "host",
  "forwarded",
  "x-real-ip",
]);

function parseHttpOrigin(raw: string, envName: string): URL {
  const url = new URL(raw.replace(/\/+$/, ""));
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(`${envName} deve usar protocolo http ou https`);
  }
  return url;
}

function getApiOrigin(): URL {
  return parseHttpOrigin(
    process.env.TRAINING_API_ORIGIN ?? "http://127.0.0.1:8000",
    "TRAINING_API_ORIGIN",
  );
}

function getPublicOrigin(): URL {
  return parseHttpOrigin(
    process.env.TRAINING_PUBLIC_ORIGIN ?? "http://localhost:3000",
    "TRAINING_PUBLIC_ORIGIN",
  );
}

function getMaxBodyBytes(): number {
  const raw = process.env.TRAINING_PROXY_MAX_BODY_BYTES;
  if (!raw) {
    return DEFAULT_MAX_BODY_BYTES;
  }
  const parsed = Number(raw);
  if (!Number.isInteger(parsed) || parsed <= 0) {
    return DEFAULT_MAX_BODY_BYTES;
  }
  return parsed;
}

function collectConnectionTokens(value: string | string[] | null | undefined): Set<string> {
  const tokens = new Set<string>();
  if (!value) {
    return tokens;
  }
  const values = Array.isArray(value) ? value : [value];
  for (const entry of values) {
    for (const part of entry.split(",")) {
      const token = part.trim().toLowerCase();
      if (token) {
        tokens.add(token);
      }
    }
  }
  return tokens;
}

function payloadTooLargeResponse(): Response {
  return Response.json(
    { detail: "Corpo da requisição excede o limite permitido." },
    { status: 413 },
  );
}

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await context.params;
  const apiOrigin = getApiOrigin();
  const publicOrigin = getPublicOrigin();
  const maxBodyBytes = getMaxBodyBytes();

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";

  // F1/S1: validar Content-Length antes de abrir conexão ou ler stream.
  const rawContentLength = request.headers.get("content-length");
  if (hasBody && rawContentLength !== null) {
    if (!/^\d+$/.test(rawContentLength.trim())) {
      return Response.json({ detail: "Content-Length inválido." }, { status: 400 });
    }
    const declaredBytes = Number(rawContentLength.trim());
    if (!Number.isSafeInteger(declaredBytes) || declaredBytes > maxBodyBytes) {
      return payloadTooLargeResponse();
    }
  }

  const targetPath = `/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  const isHttps = apiOrigin.protocol === "https:";
  const transport = isHttps ? https : http;

  // F4: coletar cabeçalhos adicionais nomeados em Connection na requisição.
  const clientConnectionTokens = collectConnectionTokens(request.headers.get("connection"));
  const outgoingHeaders: Record<string, string> = {};

  request.headers.forEach((value, key) => {
    const lower = key.toLowerCase();
    if (
      HOP_BY_HOP_HEADERS.has(lower) ||
      clientConnectionTokens.has(lower) ||
      STRIPPED_CLIENT_HEADERS.has(lower) ||
      lower.startsWith("x-forwarded-")
    ) {
      return;
    }
    outgoingHeaders[lower] = value;
  });

  if (!hasBody) {
    delete outgoingHeaders["content-length"];
  }

  // F3/S2: construir autoridade e esquema exclusivamente a partir de TRAINING_PUBLIC_ORIGIN.
  outgoingHeaders["host"] = publicOrigin.host;
  outgoingHeaders["x-forwarded-proto"] = publicOrigin.protocol.replace(":", "");

  return new Promise<Response>((resolve, reject) => {
    let settled = false;
    const finish = (response: Response) => {
      if (!settled) {
        settled = true;
        resolve(response);
      }
    };
    const fail = (err: unknown) => {
      if (!settled) {
        settled = true;
        reject(err);
      }
    };

    const upstreamReq = transport.request(
      {
        hostname: apiOrigin.hostname,
        port: apiOrigin.port || (isHttps ? 443 : 80),
        method,
        path: targetPath,
        headers: outgoingHeaders,
      },
      (upstreamRes) => {
        const status = upstreamRes.statusCode ?? 502;
        const responseHeaders = new Headers();
        // F4: remover também cabeçalhos nomeados em Connection na resposta do upstream.
        const upstreamConnectionTokens = collectConnectionTokens(upstreamRes.headers["connection"]);

        for (const [key, value] of Object.entries(upstreamRes.headers)) {
          const lower = key.toLowerCase();
          if (
            value === undefined ||
            HOP_BY_HOP_HEADERS.has(lower) ||
            upstreamConnectionTokens.has(lower)
          ) {
            continue;
          }
          if (Array.isArray(value)) {
            for (const item of value) {
              responseHeaders.append(key, item);
            }
          } else {
            responseHeaders.set(key, value);
          }
        }

        if (status === 204 || status === 304) {
          upstreamRes.resume();
          finish(new Response(null, { status, headers: responseHeaders }));
          return;
        }

        const stream = new ReadableStream<Uint8Array>({
          start(controller) {
            upstreamRes.on("data", (chunk: Buffer) => {
              controller.enqueue(new Uint8Array(chunk));
              if (controller.desiredSize !== null && controller.desiredSize <= 0) {
                upstreamRes.pause();
              }
            });
            upstreamRes.on("end", () => {
              controller.close();
            });
            upstreamRes.on("error", (err) => {
              controller.error(err);
            });
          },
          pull() {
            upstreamRes.resume();
          },
          cancel() {
            upstreamRes.destroy();
          },
        });

        finish(new Response(stream, { status, headers: responseHeaders }));
      },
    );

    upstreamReq.on("error", (err) => {
      fail(err);
    });

    if (!hasBody || !request.body) {
      upstreamReq.end();
      return;
    }

    // F1/S1: encaminhar corpo em stream com contagem de bytes e corte imediato em 413.
    const reader = request.body.getReader();
    let totalBytes = 0;

    void (async () => {
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) {
            break;
          }
          if (!value || value.byteLength === 0) {
            continue;
          }
          totalBytes += value.byteLength;
          if (totalBytes > maxBodyBytes) {
            await reader.cancel("Payload too large");
            finish(payloadTooLargeResponse());
            upstreamReq.destroy();
            return;
          }
          if (upstreamReq.destroyed) {
            await reader.cancel();
            return;
          }
          const canContinue = upstreamReq.write(value);
          if (!canContinue) {
            await new Promise<void>((res) => {
              const done = () => {
                upstreamReq.off("drain", done);
                upstreamReq.off("close", done);
                upstreamReq.off("error", done);
                res();
              };
              upstreamReq.once("drain", done);
              upstreamReq.once("close", done);
              upstreamReq.once("error", done);
            });
          }
        }
        if (!upstreamReq.destroyed) {
          upstreamReq.end();
        }
      } catch (err) {
        upstreamReq.destroy();
        fail(err);
      }
    })();
  });
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  return proxyRequest(request, context);
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  return proxyRequest(request, context);
}

export async function PUT(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  return proxyRequest(request, context);
}

export async function PATCH(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  return proxyRequest(request, context);
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  return proxyRequest(request, context);
}
