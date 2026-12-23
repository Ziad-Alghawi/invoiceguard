import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell, initials } from "@/components/app-shell";
import type { Role } from "@/lib/invoices";
import { html } from "@/test/html";

const mocks = vi.hoisted(() => ({
  pathname: "/invoices",
  role: "reviewer" as Role,
}));

vi.mock("next/server", () => ({ connection: async () => undefined }));
vi.mock("next/navigation", () => ({ usePathname: () => mocks.pathname }));
vi.mock("@/app/actions", () => ({ logout: vi.fn(), setLocale: vi.fn() }));
vi.mock("@/lib/api", () => ({
  apiGet: async () => ({
    id: "1",
    email: "someone@example.com",
    display_name: "Demo Reviewer",
    role: mocks.role,
  }),
}));

async function shell() {
  const page = document.createElement("div");
  page.innerHTML = await html(<AppShell>Inhalt</AppShell>, "de");
  return page;
}

const links = (page: HTMLElement) =>
  [...page.querySelectorAll("li a")].map((link) => link.textContent);

beforeEach(() => {
  mocks.pathname = "/invoices";
  mocks.role = "reviewer";
  vi.stubEnv("DEMO_LOGIN_EMAIL", "");
  vi.stubEnv("DEMO_LOGIN_PASSWORD", "");
  vi.stubEnv("DEMO_APPROVER_EMAIL", "");
  vi.stubEnv("DEMO_APPROVER_PASSWORD", "");
});

describe("AppShell", () => {
  it.each([
    ["/invoices", "Rechnungen"],
    ["/invoices/0b8f7f0e-0000-4000-8000-000000000001", "Rechnungen"],
    ["/upload", "Hochladen"],
    ["/suppliers/7", "Lieferanten"],
  ])("marks the current page: %s is %s", async (pathname, name) => {
    mocks.pathname = pathname;
    const current = (await shell()).querySelectorAll("[aria-current]");
    expect([...current].map((link) => link.textContent)).toEqual([name]);
    expect(current[0].getAttribute("aria-current")).toBe("page");
  });

  it("shows Jobs and the security events to approvers only", async () => {
    const all = [
      "Rechnungen",
      "Hochladen",
      "Mails",
      "Zahlungen",
      "Lieferanten",
      "Freigaberegeln",
    ];
    expect(links(await shell())).toEqual(all);
    mocks.role = "approver";
    expect(links(await shell())).toEqual([
      ...all,
      "Jobs",
      "Sicherheitsereignisse",
    ]);
  });

  it("says that the data is reset only where the demo logins are configured", async () => {
    const line = "Beispieldaten, jede Nacht zurückgesetzt.";
    expect((await shell()).textContent).not.toContain(line);
    vi.stubEnv("DEMO_LOGIN_EMAIL", "demo@example.com");
    vi.stubEnv("DEMO_LOGIN_PASSWORD", "shared-demo-pass"); // pragma: allowlist secret
    expect((await shell()).textContent).toContain(line);
  });

  it("starts with the skip link to the content", async () => {
    const page = await shell();
    const skip = page.querySelector("a, button")!;
    expect(skip.textContent).toBe("Zum Inhalt springen");
    const id = skip.getAttribute("href")!.slice(1);
    expect(page.querySelector(`[id="${id}"]`)?.textContent).toContain("Inhalt");
  });
});

describe("initials", () => {
  it.each([
    ["Demo Reviewer", "DR"],
    ["Anna Maria von Beispiel", "AB"],
    ["admin", "A"],
    ["", ""],
  ])("%s → %s", (name, expected) => {
    expect(initials(name)).toBe(expected);
  });
});
