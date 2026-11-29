import { beforeEach, describe, expect, it } from "vitest";

import { applyPageMeta, PUBLIC_PAGES, SITE_URL } from "./seo";

const content = (selector: string) =>
  document.head.querySelector(selector)?.getAttribute("content");
const canonical = () => document.head.querySelector('link[rel="canonical"]')?.getAttribute("href");

describe("page meta", () => {
  beforeEach(() => {
    document.head.innerHTML = "";
    document.title = "";
  });

  it.each(Object.entries(PUBLIC_PAGES))("%s fits search result limits", (_, page) => {
    expect(page.title.length).toBeLessThan(60);
    expect(page.description.length).toBeLessThan(140);
  });

  it("indexes a public page with its own canonical", () => {
    applyPageMeta("/privacy/");
    expect(document.title).toBe(PUBLIC_PAGES["/privacy"]?.title);
    expect(content('meta[name="robots"]')).toBe("index, follow");
    expect(content('meta[name="description"]')).toBe(PUBLIC_PAGES["/privacy"]?.description);
    expect(canonical()).toBe(`${SITE_URL}/privacy`);
    expect(content('meta[property="og:url"]')).toBe(`${SITE_URL}/privacy`);
  });

  it.each(["/w/chai/c/3", "/reset-password", "/invite", "/"])("keeps %s out of search", (path) => {
    applyPageMeta("/contact");
    applyPageMeta(path);
    expect(content('meta[name="robots"]')).toBe("noindex, nofollow");
    expect(canonical()).toBeUndefined();
    expect(content('meta[property="og:url"]')).toBeUndefined();
    expect(document.title).toBe("Baithak");
  });
});
