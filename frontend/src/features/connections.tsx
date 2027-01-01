import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { Card, LINKS, Notice } from "../components/basics";
import { CheckField, TextField } from "../components/fields";
import { Form, SettingsHeader } from "../components/form";
import { Loaded, useGet } from "../components/lists";
import { useChange } from "../components/overlays";
import { api, type Connections } from "../lib/api";
import { useMany } from "../lib/format";

type Info = Connections & { need_new_password: number };
const WAYS = ["secure_wifi", "guest_page", "vpn", "cable"] as const;

export function ConnectionsPage() {
  const info = useGet<Info>(["connections"], "/settings/connections");
  return (
    <>
      <SettingsHeader page="connections" />
      <Loaded query={info}>
        {(data) => (
          <Card>
            <ConnectionsForm start={data} />
          </Card>
        )}
      </Loaded>
    </>
  );
}

/** Also a step of the setup. */
export function ConnectionsForm({
  start,
  button,
  done,
}: {
  start: Info;
  button?: string;
  done?: () => void;
}) {
  const { t } = useTranslation();
  const many = useMany();
  const [data, setData] = useState<Connections>(() => ({
    secure_wifi: start.secure_wifi,
    guest_page: start.guest_page,
    vpn: start.vpn,
    cable: start.cable,
  }));
  const save = useChange({
    run: () => api("PUT", "/settings/connections", data),
    done: button ? undefined : t("common.saved"),
    refresh: ["connections", "user"],
    after: done,
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={button ?? t("common.save")}
      busy={save.isPending}
      error={save.error}
      fields={[...WAYS]}
    >
      {WAYS.map((way) => (
        <CheckField
          key={way}
          label={t(`connections.${way}.title`)}
          help={{ secure_wifi: "secure_wifi", guest_page: "guest_page", vpn: "vpn", cable: "cable" }[way]}
          hint={t(`connections.${way}.text`)}
          name={way}
          error={save.error}
          checked={data[way]}
          onChange={(on) => setData({ ...data, [way]: on })}
        />
      ))}
      {data.secure_wifi && (
        <Notice>
          <p>{t("connections.certificateLater")}</p>
        </Notice>
      )}
      {start.need_new_password > 0 && (
        <Notice state="warning">
          <p>{many("connections.needPassword", start.need_new_password)}</p>
          <Link to="/users" className={LINKS.quiet}>
            {t("connections.toUsers")}
          </Link>
        </Notice>
      )}
    </Form>
  );
}

interface Server {
  address: string | null;
  used: string;
}

/** The address that is written into all router instructions. */
export function ServerAddressForm({ button, done }: { button?: string; done?: () => void }) {
  const server = useGet<Server>(["server"], "/settings/server");
  return <Loaded query={server}>{(data) => <AddressForm start={data} button={button} done={done} />}</Loaded>;
}

function AddressForm({ start, button, done }: { start: Server; button?: string; done?: () => void }) {
  const { t } = useTranslation();
  const [address, setAddress] = useState(start.address ?? start.used);
  const save = useChange({
    run: () => {
      // Left as found: then it follows when the server moves to another address.
      const own = address.trim() === start.used && !start.address ? null : address.trim() || null;
      return api("PUT", "/settings/server", { address: own });
    },
    done: button ? undefined : t("common.saved"),
    refresh: ["server"],
    after: done,
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={button ?? t("common.save")}
      busy={save.isPending}
      error={save.error}
      fields={["address"]}
    >
      <TextField
        technical
        label={t("server.address")}
        help="server_address"
        name="address"
        hint={t("server.hint")}
        error={save.error}
        value={address}
        onChange={(e) => setAddress(e.target.value)}
      />
      <Notice state="warning">
        <p>{t("server.keep")}</p>
      </Notice>
    </Form>
  );
}

export function ServerPage() {
  return (
    <>
      <SettingsHeader page="server" />
      <Card>
        <ServerAddressForm />
      </Card>
    </>
  );
}
