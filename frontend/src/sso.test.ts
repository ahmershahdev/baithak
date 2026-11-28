import { describe, expect, it } from "vitest";

import { ssoStartUrl, workspaceSlug } from "./api/sso";

describe("company sign-in", () => {
  it("finds the workspace address in what people paste", () => {
    expect(workspaceSlug("acme")).toBe("acme");
    expect(workspaceSlug("  Acme ")).toBe("acme");
    expect(workspaceSlug("/w/acme/channels")).toBe("acme");
    expect(workspaceSlug("https://baithak.ahmershah.dev/w/acme-ops?x=1")).toBe("acme-ops");
  });

  it("starts at the backend with the page to come back to", () => {
    expect(ssoStartUrl("acme")).toBe("/api/v1/auth/sso/acme/start/");
    expect(ssoStartUrl("acme", "/w/acme/c/4")).toBe(
      "/api/v1/auth/sso/acme/start/?next=%2Fw%2Facme%2Fc%2F4",
    );
  });
});
