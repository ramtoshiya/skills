import type { BbPluginApi } from "@get-bb/plugin-sdk";
import { readAgyUsage } from "./agy";
import { GET_RESOURCE, LIST_RESOURCES, type Measurement, usageSourceContract } from "./contract";
import { registerQuotaRetry } from "./quota-retry";

const RESOURCE_ID = "antigravity";
const PROVIDER_ID = "acp-antigravity";
const CACHE_MS = 60_000;

export default function plugin(bb: BbPluginApi) {
  registerQuotaRetry(bb);

  let last: { measurement: Measurement; at: number } | null = null;
  let pending: Promise<Measurement> | null = null;

  const measure = (): Promise<Measurement> => {
    pending ??= readAgyUsage()
      .then((usage) => {
        const now = Date.now();
        const observedAt = usage.status === "ok" ? now : (last?.measurement.observedAt ?? null);
        last = { measurement: { accountKey: null, observedAt, usage }, at: now };
        return last.measurement;
      })
      .finally(() => { pending = null; });
    return pending;
  };

  bb.rpc.register(usageSourceContract, {
    async [LIST_RESOURCES]() {
      const [config, hosts] = await Promise.all([bb.sdk.system.config(), bb.sdk.hosts.list()]);
      const host = hosts.find(({ id }) => id === config.primaryHostId);
      if (!host) return { resources: [] };
      return {
        resources: [{
          accountKey: null,
          id: RESOURCE_ID,
          providerId: PROVIDER_ID,
          label: "Antigravity",
          scope: { kind: "host" as const, hostId: host.id, hostName: host.name },
        }],
      };
    },
    async [GET_RESOURCE]({ resourceId, refresh }) {
      if (resourceId !== RESOURCE_ID) throw new Error("Usage resource no longer exists.");
      if (!refresh && last && Date.now() - last.at < CACHE_MS) return last.measurement;
      return measure();
    },
  }, {
    experimental_discoverable: true,
    experimental_description: "Antigravity (agy) quota for bb's Provider usage card, read from `agy usage --json` on this machine.",
  });
}
