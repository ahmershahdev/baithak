import { useState, type SubmitEvent } from "react";
import { useSearchParams } from "react-router";

import { ssoStartUrl, useConfirmSso, useSsoSignUp, workspaceSlug } from "../api/sso";
import { ApiError } from "../api/workspaces";
import { AuthLayout, Button, ErrorMessage, Field, TextLink } from "../components/ui";
import { textField } from "../forms";
import { safePath } from "../next";

const SLUG = /^[-a-z0-9_]+$/;

export function CompanySignIn() {
  const [params] = useSearchParams();
  const next = safePath(params.get("next"));
  const [problem, setProblem] = useState<string | null>(null);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const slug = workspaceSlug(textField(new FormData(event.currentTarget), "workspace"));
    if (!SLUG.test(slug)) {
      setProblem("Type the workspace address, the part after /w/.");
      return;
    }
    window.location.assign(ssoStartUrl(slug, next));
  }

  return (
    <AuthLayout
      title="Sign in through your company"
      intro="If your workspace uses its own sign-in, such as Okta, Entra ID or Keycloak."
    >
      <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
        <Field
          label="Workspace address"
          name="workspace"
          placeholder="acme"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          required
          hint="The part after /w/ in your workspace's link."
          errors={problem ? [problem] : undefined}
        />
        <Button type="submit">Continue</Button>
      </form>
      <p className="mt-6 text-text-muted">
        <TextLink to="/signin">Back to sign in</TextLink>
      </p>
    </AuthLayout>
  );
}

export function SsoConfirm() {
  const pending = useSsoSignUp();
  const confirm = useConfirmSso();
  const [problem, setProblem] = useState<string | null>(null);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setProblem(null);
    confirm.mutate(textField(new FormData(event.currentTarget), "code"), {
      onSuccess: ({ next }) => {
        // A full load, so the app starts over signed in.
        window.location.assign(safePath(next) ?? "/");
      },
      onError: (failure) => {
        setProblem(
          failure instanceof ApiError
            ? (failure.problems.detail ?? "That code didn't work.")
            : "Could not reach Baithak. Try again.",
        );
      },
    });
  }

  if (pending.isPending) {
    return (
      <p role="status" className="p-8 text-text-muted">
        Loading
      </p>
    );
  }
  if (!pending.data) {
    return (
      <AuthLayout title="Nothing to confirm" intro="This step has expired or was already done.">
        <TextLink to="/sso">Sign in through your company again</TextLink>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Confirm your email"
      intro={`This is your first sign-in to ${pending.data.workspace}. We sent a 6-digit code to ${pending.data.email}; it expires in 10 minutes.`}
    >
      <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
        {problem && <ErrorMessage>{problem}</ErrorMessage>}
        <Field
          label="Code"
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          required
        />
        <Button type="submit" busy={confirm.isPending} busyLabel="Checking">
          Make my account
        </Button>
      </form>
    </AuthLayout>
  );
}
