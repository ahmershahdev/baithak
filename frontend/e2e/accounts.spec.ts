import { expect, test } from "@playwright/test";

import { codeIn, mailTo } from "./mail";
import { closePeople, createWorkspace, newPassword, PASSWORD, signUp } from "./people";

test.afterEach(closePeople);

test("sign out, a wrong password, then sign in", async ({ browser }) => {
  const amna = await signUp(browser, "Amna");
  const { page } = amna;
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/signin/);

  await page.getByLabel("Email").fill(amna.email);
  await page.getByLabel("Password", { exact: true }).fill(newPassword());
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("The email or password is wrong.")).toBeVisible();

  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: `Welcome, ${amna.name}` })).toBeVisible();
});

test("a forgotten password is reset with the emailed code", async ({ browser }) => {
  const amna = await signUp(browser, "Amna");
  const { page } = amna;
  await page.getByRole("button", { name: "Sign out" }).click();

  await page.goto("/forgot-password");
  await page.getByLabel("Email").fill(amna.email);
  await page.getByRole("button", { name: /send/i }).click();
  await page.getByRole("link", { name: "Enter the code" }).click();

  const changed = newPassword();
  const code = codeIn(await mailTo(amna.email, "reset code"));
  await page.getByLabel("Code").fill(code);
  await page.getByLabel("New password").fill(changed);
  await page.getByRole("button", { name: /save/i }).click();
  await expect(page.getByRole("heading", { name: "Password changed" })).toBeVisible();

  await page.goto("/signin");
  await page.getByLabel("Email").fill(amna.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("The email or password is wrong.")).toBeVisible();
  await page.getByLabel("Password", { exact: true }).fill(changed);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: `Welcome, ${amna.name}` })).toBeVisible();
});

test("an outsider can't see or reach a workspace", async ({ browser }) => {
  const amna = await signUp(browser, "Amna");
  const slug = await createWorkspace(amna, "Private Room");
  const omar = await signUp(browser, "Omar");

  await omar.page.goto(`/w/${slug}`);
  await expect(omar.page).toHaveURL(/\/$/);
  await expect(omar.page.getByText("Private Room")).toHaveCount(0);
  const answer = await omar.page.request.get(`/api/v1/workspaces/${slug}/channels/`);
  expect(answer.status()).toBe(404);

  const signedOut = await (await browser.newContext()).newPage();
  await signedOut.goto(`/w/${slug}/c/1`);
  await expect(signedOut).toHaveURL(/\/signin\?next=/);
});

test("search engines see the public pages only", async ({ page, request }) => {
  await page.goto("/privacy");
  await expect(page).toHaveTitle("Privacy at Baithak");
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
    "href",
    "https://baithak.ahmershah.dev/privacy",
  );
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "index, follow");
  await expect(page.locator('meta[http-equiv="Content-Security-Policy"]')).toHaveCount(1);

  await page.goto("/reset-password");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(0);

  for (const file of ["/robots.txt", "/sitemap.xml", "/llms.txt", "/llms-full.txt"]) {
    const answer = await request.get(file);
    expect(answer.ok(), file).toBe(true);
  }
  expect(await (await request.get("/robots.txt")).text()).toContain("Disallow: /w/");
});
