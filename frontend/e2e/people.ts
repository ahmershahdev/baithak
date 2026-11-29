import { randomBytes } from "node:crypto";

import { expect, type Browser, type BrowserContext, type Page } from "@playwright/test";

import { linkIn, mailTo } from "./mail";

/** A fresh password that meets the rules (two of each case, two digits, a symbol). */
export function newPassword() {
  return `TQ-ab-${randomBytes(8).toString("hex")}-77`;
}

export const PASSWORD = newPassword();

export type Person = { email: string; handle: string; name: string; page: Page };

/** A new name and address for each test, so tests never share accounts. */
export function newPerson(first: string) {
  const id = randomBytes(4).toString("hex");
  const handle = `${first.toLowerCase()}${id}`;
  return { email: `${handle}@e2e.example`, handle, name: `${first} ${id}` };
}

const opened: BrowserContext[] = [];

/** Closes every browser a test signed up, and with them their sockets. */
export async function closePeople() {
  await Promise.all(opened.splice(0).map((context) => context.close()));
}

/** Signs up through the form and confirms the email through the link that was mailed. */
export async function signUp(browser: Browser, first: string): Promise<Person> {
  const person = newPerson(first);
  const context = await browser.newContext();
  opened.push(context);
  const page = await context.newPage();
  await page.goto("/signup");
  await page.getByLabel("Email").fill(person.email);
  await page.getByLabel("Handle").fill(person.handle);
  await page.getByLabel("Display name").fill(person.name);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText(/check your email/i)).toBeVisible();

  const mail = await mailTo(person.email, "Confirm your email");
  await page.goto(linkIn(mail, "/verify-email"));
  await page.getByRole("button", { name: "Confirm email and sign in" }).click();
  await expect(page.getByRole("heading", { name: `Welcome, ${person.name}` })).toBeVisible();
  return { ...person, page };
}

/** Creates a workspace from the home page and returns its slug. */
export async function createWorkspace(person: Person, name: string): Promise<string> {
  const { page } = person;
  await page.getByLabel("Workspace name").fill(name);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await page.waitForURL(/\/w\/[^/]+$/);
  return new URL(page.url()).pathname.split("/")[2] ?? "";
}

/** The owner invites `guest` by email; `guest` opens the mailed link and joins. */
export async function inviteAndJoin(owner: Person, slug: string, guest: Person, role = "Member") {
  await owner.page.goto(`/w/${slug}/invitations`);
  await owner.page.getByLabel("Email").fill(guest.email);
  if (role !== "Member") {
    await owner.page.getByRole("combobox", { name: "Role" }).click();
    await owner.page.getByRole("option", { name: role }).click();
  }
  await owner.page.getByRole("button", { name: "Send invitation" }).click();
  await expect(owner.page.getByText(`Invitation sent to ${guest.email}.`)).toBeVisible();

  const mail = await mailTo(guest.email, "invited");
  await guest.page.goto(linkIn(mail, "/invite"));
  await guest.page.getByRole("button", { name: "Accept and join" }).click();
  await guest.page.waitForURL(new RegExp(`/w/${slug}`));
}

/** Opens #general from the workspace sidebar and returns its message box. */
export async function openGeneral(page: Page, slug: string) {
  await page.goto(`/w/${slug}`);
  await page
    .getByRole("region", { name: "Channels" })
    .getByRole("link", { name: /^general\b/ })
    .click();
  return page.getByRole("combobox", { name: "Message #general" });
}

export function message(page: Page, text: string) {
  return page.getByRole("main").getByRole("listitem").filter({ hasText: text });
}
