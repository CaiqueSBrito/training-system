/**
 * Armazenamento do token CSRF exclusivamente em memória da aba (ADR-0017 / WEB-CTA-001).
 * Nunca persiste em localStorage, sessionStorage, IndexedDB ou cookie acessível por JS.
 */

let csrfToken: string | null = null;

export function getCsrfToken(): string | null {
  return csrfToken;
}

export function setCsrfToken(token: string | null): void {
  csrfToken = token && token.length > 0 ? token : null;
}

export function clearCsrfToken(): void {
  csrfToken = null;
}
