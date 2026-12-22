import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { login, loginAsDemo } from "@/app/actions";
import { apiPostAnonymous } from "@/lib/api";
import { SESSION_COOKIE } from "@/lib/session";

const setCookie = vi.hoisted(() => vi.fn());

vi.mock("next/cache", () => ({ refresh: vi.fn() }));
vi.mock("next/headers", () => ({ cookies: async () => ({ set: setCookie }) }));
vi.mock("next/navigation", () => ({
  redirect: (path: string) => {
    throw new Error(`redirect ${path}`);
  },
}));
vi.mock("next-intl/server", () => ({
  getTranslations: async () => (key: string) => key,
}));
vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(),
  apiPostAnonymous: vi.fn(),
  errorMessage: async () => "api error",
}));

// Made up for the tests.
const PASSWORD = "shared-demo-pass"; // pragma: allowlist secret
const APPROVER_PASSWORD = "shared-approver-pass"; // pragma: allowlist secret
const START = { error: null };
const post = vi.mocked(apiPostAnonymous);

function form(values: Record<string, string>): FormData {
  const data = new FormData();
  for (const [name, value] of Object.entries(values)) {
    data.set(name, value);
  }
  return data;
}

beforeEach(() => {
  vi.stubEnv("DEMO_LOGIN_EMAIL", "demo@example.com");
  vi.stubEnv("DEMO_LOGIN_PASSWORD", PASSWORD);
  vi.stubEnv("DEMO_APPROVER_EMAIL", "approver@example.com");
  vi.stubEnv("DEMO_APPROVER_PASSWORD", APPROVER_PASSWORD);
  post.mockResolvedValue(
    new Response("{}", {
      headers: { "Set-Cookie": `${SESSION_COOKIE}=token; Max-Age=60` },
    }),
  );
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.clearAllMocks();
});

describe("loginAsDemo", () => {
  it.each([
    ["reviewer", "demo@example.com", PASSWORD],
    ["approver", "approver@example.com", APPROVER_PASSWORD],
  ])(
    "logs in as %s with the server's credentials",
    async (role, email, password) => {
      await expect(loginAsDemo(START, form({ role }))).rejects.toThrow(
        "redirect /invoices",
      );
      expect(post).toHaveBeenCalledWith("/auth/login", { email, password });
      expect(setCookie).toHaveBeenCalledWith(
        SESSION_COOKIE,
        "token",
        expect.objectContaining({ httpOnly: true, maxAge: 60 }),
      );
    },
  );

  it.each(["admin", "", "REVIEWER", "toString"])(
    "rejects the unknown role %j without calling the API",
    async (role) => {
      await expect(loginAsDemo(START, form({ role }))).resolves.toEqual({
        error: "demoLogin",
      });
      expect(post).not.toHaveBeenCalled();
    },
  );

  it("rejects a known role when no demo login is configured", async () => {
    vi.stubEnv("DEMO_APPROVER_PASSWORD", "");
    await expect(
      loginAsDemo(START, form({ role: "approver" })),
    ).resolves.toEqual({ error: "demoLogin" });
    expect(post).not.toHaveBeenCalled();
  });

  it("shows the API's error", async () => {
    post.mockResolvedValue(new Response("{}", { status: 429 }));
    await expect(
      loginAsDemo(START, form({ role: "reviewer" })),
    ).resolves.toEqual({ error: "api error" });
    expect(setCookie).not.toHaveBeenCalled();
  });
});

describe("login", () => {
  it("logs in with the typed email and password", async () => {
    await expect(
      login(START, form({ email: " anna@example.com ", password: PASSWORD })),
    ).rejects.toThrow("redirect /invoices");
    expect(post).toHaveBeenCalledWith("/auth/login", {
      email: "anna@example.com",
      password: PASSWORD,
    });
  });

  it("needs both fields", async () => {
    await expect(
      login(START, form({ email: "anna@example.com" })),
    ).resolves.toEqual({ error: "loginMissing" });
    expect(post).not.toHaveBeenCalled();
  });
});
