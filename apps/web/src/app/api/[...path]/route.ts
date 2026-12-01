import http from "node:http";
import https from "node:https";
import { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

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

function getApiOrigin(): URL {
  const raw = (process.env.TRAINING_API_ORIGIN ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
  return new URL(raw);
}

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await context.params;
  const apiOrigin = getApiOrigin();
  const targetPath = `/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  const isHttps = apiOrigin.protocol === "https:";
  const transport = isHttps ? https : http;

  const outgoingHeaders: Record<string, string> = {};
  request.headers.forEach((value, key) => {
    const lower = key.toLowerCase();
    if (!HOP_BY_HOP_HEADERS.has(lower)) {
      outgoingHeaders[lower] = value;
    }
  });

  // Preserva o Host original do navegador para que require_same_origin da API
  // compare Origin com a autoridade pública (mesma origem).
  const incomingHost = request.headers.get("host");
  if (incomingHost) {
    outgoingHeaders["host"] = incomingHost;
  }

  const hasBody = !["GET", "HEAD"].includes(request.method.toUpperCase());
  const bodyBuffer = hasBody ? Buffer.from(await request.arrayBuffer()) : undefined;
  if (bodyBuffer) {
    outgoingHeaders["content-length"] = String(bodyBuffer.byteLength);
  } else {
    delete outgoingHeaders["content-length"];
  }

  return new Promise<Response>((resolve, reject) => {
    const upstreamReq = transport.request(
      {
        hostname: apiOrigin.hostname,
        port: apiOrigin.port || (isHttps ? 443 : 80),
        method: request.method,
        path: targetPath,
        headers: outgoingHeaders,
      },
      (upstreamRes) => {
        const status = upstreamRes.statusCode ?? 502;
        const responseHeaders = new Headers();

        for (const [key, value] of Object.entries(upstreamRes.headers)) {
          if (value === undefined || HOP_BY_HOP_HEADERS.has(key.toLowerCase())) {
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
          resolve(new Response(null, { status, headers: responseHeaders }));
          return;
        }

        const stream = new ReadableStream<Uint8Array>({
          start(controller) {
            upstreamRes.on("data", (chunk: Buffer) => {
              controller.enqueue(new Uint8Array(chunk));
            });
            upstreamRes.on("end", () => {
              controller.close();
            });
            upstreamRes.on("error", (err) => {
              controller.error(err);
            });
          },
          cancel() {
            upstreamRes.destroy();
          },
        });

        resolve(new Response(stream, { status, headers: responseHeaders }));
      },
    );

    upstreamReq.on("error", (err) => {
      reject(err);
    });

    if (bodyBuffer && bodyBuffer.byteLength > 0) {
      upstreamReq.write(bodyBuffer);
    }
    upstreamReq.end();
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
