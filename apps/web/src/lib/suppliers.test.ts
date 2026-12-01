import { describe, expect, it } from "vitest";

import { supplierFromForm } from "@/lib/suppliers";

describe("supplierFromForm", () => {
  it("trims, splits the domains and sends empty optional fields as null", () => {
    const form = new FormData();
    form.set("name", " Demo IT-Service GmbH ");
    form.set("street", "Testallee 5");
    form.set("postal_code", "80331");
    form.set("city", "München");
    form.set("country_code", "DE");
    form.set("contact_email", "  ");
    form.set("phone", "+49 30 23125 103");
    form.set("email_domains", "a.example, b.example\n");
    form.set("cost_centre", " IT ");
    form.set("iban", "DE58876543210000000099"); // pragma: allowlist secret

    expect(supplierFromForm(form)).toEqual({
      name: "Demo IT-Service GmbH",
      street: "Testallee 5",
      postal_code: "80331",
      city: "München",
      country_code: "DE",
      contact_email: null,
      phone: "+49 30 23125 103",
      email_domains: ["a.example", "b.example"],
      cost_centre: "IT",
    });
  });
});
