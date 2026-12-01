/**
 * T-030 (G3): testes de componente dos fluxos de conta e CSRF (WEB-CTA-001; ADR-0017).
 *
 * Dublê restrito à fronteira de rede (fetch) para validar comportamento de UI,
 * armazenamento de CSRF apenas em memória, envio de X-CSRF-Token e mensagens
 * sem enumeração de conta.
 */

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const pushMock = vi.fn();
const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
    replace: replaceMock,
    refresh: vi.fn(),
  }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/entrar",
}));

beforeEach(() => {
  pushMock.mockReset();
  replaceMock.mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("WEB-CTA-001 — Armazenamento de CSRF e cliente HTTP", () => {
  it("guarda o token CSRF apenas em memória, nunca em localStorage ou sessionStorage", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.clearCsrfToken();
    expect(csrf.getCsrfToken()).toBeNull();

    csrf.setCsrfToken("csrf-segredo-memoria-123");
    expect(csrf.getCsrfToken()).toBe("csrf-segredo-memoria-123");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(document.cookie).not.toContain("csrf-segredo-memoria-123");

    csrf.clearCsrfToken();
    expect(csrf.getCsrfToken()).toBeNull();
  });

  it("anexa X-CSRF-Token automaticamente em requisições mutáveis do cliente", async () => {
    const csrf = await import("../src/api/csrf");
    const { createApiClient } = await import("../src/api/client");

    csrf.setCsrfToken("token-csrf-teste-456");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    const client = createApiClient();
    await client.POST("/auth/logout");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const req = fetchMock.mock.calls[0]?.[0] as Request;
    expect(req.headers.get("X-CSRF-Token")).toBe("token-csrf-teste-456");
    expect(req.credentials).toBe("same-origin");
    csrf.clearCsrfToken();
  });
});

describe("WEB-CTA-001 — Formulário de entrada (LoginForm)", () => {
  it("envia credenciais, guarda CSRF em memória e redireciona para /documentos", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.clearCsrfToken();

    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ csrf_token: "csrf-login-ok" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const { LoginForm } = await import("../src/components/auth/LoginForm");
    const user = userEvent.setup();
    render(<LoginForm />);

    await user.type(screen.getByLabelText(/e-mail/i), "alice@example.com");
    await user.type(screen.getByLabelText(/senha/i), "senha-correta-123");
    await user.click(screen.getByRole("button", { name: /entrar/i }));

    await vi.waitFor(() => {
      expect(csrf.getCsrfToken()).toBe("csrf-login-ok");
    });
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(pushMock.mock.calls.length + replaceMock.mock.calls.length).toBeGreaterThan(0);

    const [firstCall] = fetchMock.mock.calls;
    const url = typeof firstCall?.[0] === "string" ? firstCall[0] : (firstCall?.[0] as Request).url;
    expect(url).toContain("/api/auth/login");
  });

  it("mostra exatamente a mesma mensagem para e-mail inexistente e senha errada", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "LOGIN_BAD_CREDENTIALS" }), {
          status: 400,
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "LOGIN_BAD_CREDENTIALS" }), {
          status: 400,
          headers: { "content-type": "application/json" },
        }),
      );

    const { LoginForm } = await import("../src/components/auth/LoginForm");
    const user = userEvent.setup();

    const { unmount } = render(<LoginForm />);
    await user.type(screen.getByLabelText(/e-mail/i), "nao-existe@example.com");
    await user.type(screen.getByLabelText(/senha/i), "qualquer-senha-123");
    await user.click(screen.getByRole("button", { name: /entrar/i }));
    const msgEmailInexistente = (await screen.findByRole("alert")).textContent?.trim();
    unmount();

    render(<LoginForm />);
    await user.type(screen.getByLabelText(/e-mail/i), "alice@example.com");
    await user.type(screen.getByLabelText(/senha/i), "senha-errada-123");
    await user.click(screen.getByRole("button", { name: /entrar/i }));
    const msgSenhaErrada = (await screen.findByRole("alert")).textContent?.trim();

    expect(msgEmailInexistente).toBeTruthy();
    expect(msgEmailInexistente).toBe(msgSenhaErrada);
  });

  it("no 429 informa para tentar mais tarde sem revelar se a conta existe", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Too Many Requests" }), {
        status: 429,
        headers: { "content-type": "application/json" },
      }),
    );

    const { LoginForm } = await import("../src/components/auth/LoginForm");
    const user = userEvent.setup();
    render(<LoginForm />);

    await user.type(screen.getByLabelText(/e-mail/i), "alice@example.com");
    await user.type(screen.getByLabelText(/senha/i), "senha-correta-123");
    await user.click(screen.getByRole("button", { name: /entrar/i }));

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toMatch(/mais tarde|tentativas/i);
    expect(alerta.textContent).not.toMatch(/não existe|cadastrad|encontrad/i);
  });
});

describe("WEB-CTA-001 — Cadastro, saída e troca de senha", () => {
  it("RegisterForm valida tamanho mínimo de 12 caracteres sem chamar a API", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    const { RegisterForm } = await import("../src/components/auth/RegisterForm");
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText(/e-mail/i), "nova@example.com");
    await user.type(screen.getByLabelText(/^senha$/i), "curta");
    await user.type(screen.getByLabelText(/confirmar senha/i), "curta");
    await user.click(screen.getByRole("button", { name: /criar conta/i }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("ChangePasswordForm envia X-CSRF-Token e limpa CSRF após 204", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-troca-senha-789");

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    const { ChangePasswordForm } = await import("../src/components/auth/ChangePasswordForm");
    const user = userEvent.setup();
    render(<ChangePasswordForm />);

    await user.type(screen.getByLabelText(/senha atual/i), "senha-antiga-123");
    await user.type(screen.getByLabelText(/^nova senha$/i), "senha-nova-muito-segura-123");
    await user.type(screen.getByLabelText(/confirmar nova senha/i), "senha-nova-muito-segura-123");
    await user.click(screen.getByRole("button", { name: /alterar senha/i }));

    await vi.waitFor(() => {
      expect(csrf.getCsrfToken()).toBeNull();
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const req = fetchMock.mock.calls[0]?.[0] as Request;
    expect(req.headers.get("X-CSRF-Token")).toBe("csrf-troca-senha-789");
  });

  it("AccountHeader chama POST /api/auth/logout com X-CSRF-Token e limpa CSRF ao clicar em Sair", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-logout-321");

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    const { AccountHeader } = await import("../src/components/auth/AccountHeader");
    const user = userEvent.setup();
    render(<AccountHeader email="alice@example.com" />);

    expect(screen.getByText("alice@example.com")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /sair/i }));

    await vi.waitFor(() => {
      expect(csrf.getCsrfToken()).toBeNull();
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const req = fetchMock.mock.calls[0]?.[0] as Request;
    expect(req.headers.get("X-CSRF-Token")).toBe("csrf-logout-321");
  });
});
