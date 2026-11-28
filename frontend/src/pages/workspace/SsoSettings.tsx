import { useState, type SubmitEvent } from "react";

import type { ApiErrors } from "../../api/client";
import { useDisconnectSso, useSaveSso, useSsoSettings } from "../../api/sso";
import { ApiError } from "../../api/workspaces";
import { Button, ErrorMessage, Field, Notice } from "../../components/ui";
import { ConfirmButton, Panel } from "../../components/workspace";
import { textField } from "../../forms";

export function SsoSettings({ slug }: { slug: string }) {
  const settings = useSsoSettings(slug);
  const save = useSaveSso(slug);
  const disconnect = useDisconnectSso(slug);
  const [errors, setErrors] = useState<ApiErrors>({ fields: {} });
  const [saved, setSaved] = useState(false);

  if (!settings.data) return null;
  const current = settings.data;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setErrors({ fields: {} });
    setSaved(false);
    save.mutate(
      {
        issuer: textField(form, "issuer"),
        client_id: textField(form, "client_id"),
        client_secret: textField(form, "client_secret"),
        enforced: form.get("enforced") === "on",
      },
      {
        onSuccess: () => {
          setSaved(true);
        },
        onError: (failure) => {
          setErrors(
            failure instanceof ApiError
              ? failure.problems
              : { detail: "Could not reach Baithak. Try again.", fields: {} },
          );
        },
      },
    );
  }

  return (
    <Panel className="settle flex flex-col gap-4 p-5 sm:p-6">
      <div className="flex flex-col gap-1">
        <h2 className="font-display text-lg font-semibold">Company sign-in</h2>
        <p className="text-sm text-text-muted">
          Let people sign in through your own OpenID Connect provider (Okta, Entra ID, Keycloak).
          Register Baithak there as a web app with this redirect address:
        </p>
        <p className="font-mono text-sm break-all">{current.redirect_uri}</p>
      </div>
      <form
        key={current.issuer}
        onSubmit={submit}
        className="flex max-w-xl flex-col gap-4"
        noValidate
      >
        {errors.detail && <ErrorMessage>{errors.detail}</ErrorMessage>}
        {saved && <Notice>Saved. People can now sign in through your company.</Notice>}
        <Field
          label="Issuer address"
          name="issuer"
          type="url"
          placeholder="https://acme.okta.com"
          defaultValue={current.issuer}
          required
          errors={errors.fields.issuer}
        />
        <Field
          label="Client id"
          name="client_id"
          defaultValue={current.client_id}
          autoComplete="off"
          required
          errors={errors.fields.client_id}
        />
        <Field
          label="Client secret"
          name="client_secret"
          type="password"
          autoComplete="off"
          placeholder={current.connected ? "Leave empty to keep the current one" : ""}
          required={!current.connected}
          errors={errors.fields.client_secret}
        />
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            name="enforced"
            defaultChecked={current.enforced}
            className="mt-1 size-4 accent-accent"
          />
          <span>
            Require it for everyone but owners
            <span className="block text-sm text-text-muted">
              Others signed in another way are asked to sign in through your company before they can
              open the workspace. Owners can always get in, so a broken setup can be fixed.
            </span>
          </span>
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" busy={save.isPending} busyLabel="Checking the provider">
            {current.connected ? "Save" : "Connect"}
          </Button>
          {current.connected && (
            <ConfirmButton
              label="Disconnect"
              confirmLabel="Yes, disconnect"
              busy={disconnect.isPending}
              onConfirm={() => {
                disconnect.mutate();
              }}
            />
          )}
        </div>
      </form>
    </Panel>
  );
}
