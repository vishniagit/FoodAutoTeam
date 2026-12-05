import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { webPush as t } from "../../i18n/terms";
import { result } from "../../shell/model";
import { DateValue, Failure, State } from "../../ui/Operations";
import { Button, Card, Switch } from "../../ui/primitives";
import { clock } from "./model";
import "./external-access.css";

// Shared with the service worker. This ID identifies a device; inbox access
// still requires a session belonging to its owner.
const deviceCache = "slimteam-push-device-v1";
const deviceKey = "/notification/device";

function base64url(bytes: Uint8Array) {
  return btoa(String.fromCharCode(...bytes))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replace(/=+$/, "");
}

function applicationKey(value: string) {
  const padded = value.padEnd(Math.ceil(value.length / 4) * 4, "=");
  return Uint8Array.from(
    atob(padded.replaceAll("-", "+").replaceAll("_", "/")),
    (char) => char.charCodeAt(0),
  );
}

async function deviceHash(subscription: PushSubscription | null) {
  if (!subscription) return null;
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(new URL(subscription.endpoint).href),
  );
  return [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

export default function PushSettings({ subject }: { subject: string }) {
  const client = useQueryClient();
  const key = ["platform", "settings", "push", subject];
  const supported =
    window.isSecureContext &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window;
  const [fingerprint, setFingerprint] = useState<string | null>(null);
  const [permission, setPermission] = useState(
    supported ? Notification.permission : "unsupported",
  );
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => result(api.GET("/v3/settings/push", { signal })),
  });
  const data = query.data;
  const device = data?.devices.find((row) => row.endpoint_hash === fingerprint);
  const identity = device?.id;

  useEffect(() => {
    if (identity && "caches" in window) {
      void caches.open(deviceCache)
        .then((cache) => cache.put(deviceKey, new Response(identity)))
        .catch(() => undefined);
    }
  }, [identity]);

  useEffect(() => {
    if (!supported) return;
    let active = true;
    async function readDevice() {
      setPermission(Notification.permission);
      try {
        const registration = await navigator.serviceWorker.getRegistration();
        const value = await deviceHash(
          (await registration?.pushManager.getSubscription()) ?? null,
        );
        if (active) setFingerprint(value);
      } catch {
        if (active) setFingerprint(null);
      }
    }
    void readDevice();
    window.addEventListener("focus", readDevice);
    return () => {
      active = false;
      window.removeEventListener("focus", readDevice);
    };
  }, [supported, subject]);

  const subscribe = useMutation({
    mutationFn: async (publicKey: string) => {
      const next = await Notification.requestPermission();
      setPermission(next);
      if (next !== "granted") return;
      const registration = await navigator.serviceWorker.getRegistration();
      if (!registration?.active) throw new Error(t.error);
      let previous = await registration.pushManager.getSubscription();
      const previousKey = previous?.options.applicationServerKey;
      if (previous && (!previousKey || base64url(new Uint8Array(previousKey)) !== publicKey)) {
        await previous.unsubscribe();
        previous = null;
      }
      const subscription = previous ?? await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: applicationKey(publicKey),
      });
      try {
        const p256dh = subscription.getKey("p256dh");
        const auth = subscription.getKey("auth");
        if (!p256dh || !auth) throw new Error(t.error);
        const row = await result(
          api.POST("/v3/settings/push/devices", {
            body: {
              endpoint: subscription.endpoint,
              p256dh: base64url(new Uint8Array(p256dh)),
              auth: base64url(new Uint8Array(auth)),
            },
          }),
        );
        const cache = await caches.open(deviceCache);
        await cache.put(deviceKey, new Response(row.id));
        setFingerprint(row.endpoint_hash);
      } catch (error) {
        if (!previous) await subscription.unsubscribe();
        throw error;
      }
    },
    onSuccess: () => void client.invalidateQueries({ queryKey: key }),
  });
  const remove = useMutation({
    mutationFn: async (identity: string) => {
      const response = await api.DELETE(
        "/v3/settings/push/devices/{identity}",
        { params: { path: { identity } } },
      );
      if (!response.response.ok && response.response.status !== 404)
        throw new Error(t.error);
      if (identity === device?.id) {
        setFingerprint(null);
        if ("caches" in window) {
          const cache = await caches.open(deviceCache);
          await cache.delete(deviceKey);
        }
        const registration = await navigator.serviceWorker.getRegistration();
        const subscription = await registration?.pushManager.getSubscription();
        await subscription?.unsubscribe();
      }
    },
    onSettled: () => void client.invalidateQueries({ queryKey: key }),
  });
  const quiet = useMutation({
    mutationFn: (enabled: boolean) =>
      result(api.PUT("/v3/settings/push/quiet", { body: { enabled } })),
    onSuccess: (value) => client.setQueryData(key, value),
  });

  return (
    <Card title={t.title}>
      <div className="stack">
        <State query={query} />
        {data && (
          <>
            <p role="status">
              {!data.available
                ? t.notConfigured
                : !supported
                  ? t.unsupported
                  : permission === "denied"
                    ? t.denied
                    : device
                      ? t.subscribed
                      : t.intro}
            </p>
            {supported &&
              permission !== "denied" &&
              !device &&
              data.public_key && (
                <Button
                  variant="primary"
                  disabled={subscribe.isPending}
                  onClick={() => subscribe.mutate(data.public_key!)}
                >
                  {t.subscribe}
                </Button>
              )}
            <Failure error={subscribe.error ?? remove.error ?? quiet.error} />
            <Switch
              label={t.quiet}
              checked={data.quiet_enabled}
              disabled={quiet.isPending}
              onChange={(value) => quiet.mutate(value)}
            />
            <p className="muted small">
              {t.quietHint(clock(data.quiet_start), clock(data.quiet_end))}
            </p>
            <h3>{t.devices}</h3>
            {data.devices.length === 0 ? (
              <p className="muted">{t.noDevices}</p>
            ) : (
              <ul className="ext-list">
                {data.devices.map((item) => (
                  <li className="ext-item" key={item.id}>
                    <div className="ext-item-main">
                      <strong>
                        {item.id === device?.id
                          ? t.current
                          : browserName(item.user_agent)}
                      </strong>
                      <p>
                        {t.lastDelivery} {" · "}
                        {item.last_delivered_at ? (
                          <DateValue
                            value={item.last_delivered_at}
                            time
                            zone="Europe/Moscow"
                          />
                        ) : (
                          t.noDelivery
                        )}
                      </p>
                    </div>
                    <Button
                      disabled={remove.isPending}
                      onClick={() => remove.mutate(item.id)}
                    >
                      {t.unsubscribe}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </Card>
  );
}

function browserName(agent: string) {
  if (/Edg\//.test(agent)) return "Microsoft Edge";
  if (/Firefox\//.test(agent)) return "Firefox";
  if (/Chrom(?:e|ium)\//.test(agent)) return "Chromium";
  if (/Safari\//.test(agent)) return "Safari";
  return t.unknownDevice;
}
