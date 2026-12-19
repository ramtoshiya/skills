import { defineRpcContract } from "@get-bb/plugin-sdk";
import { z } from "zod";

export const LIST_RESOURCES = "provider-usage.v1.listResources";
export const GET_RESOURCE = "provider-usage.v1.getResource";

const account = { plan: z.null(), accountEmail: z.null(), planLabel: z.null() };

const UsageWindow = z.object({
  kind: z.literal("custom"),
  id: z.string().min(1),
  label: z.string().min(1),
  usedPercent: z.number().nonnegative(),
  resetsAt: z.string().nullable(),
  model: z.string().nullable(),
  cost: z.null(),
});

const Usage = z.discriminatedUnion("status", [
  z.object({ status: z.literal("ok"), ...account, windows: z.array(UsageWindow) }),
  z.object({ status: z.literal("not_installed"), ...account }),
  z.object({ status: z.literal("unauthenticated"), ...account }),
  z.object({ status: z.literal("error"), ...account, message: z.string() }),
]);
export type Usage = z.infer<typeof Usage>;
export type UsageWindow = z.infer<typeof UsageWindow>;

const Resource = z.object({
  accountKey: z.null(),
  id: z.string().min(1),
  providerId: z.string().min(1),
  label: z.string().min(1),
  scope: z.object({ kind: z.literal("host"), hostId: z.string().min(1), hostName: z.string().min(1) }),
});

const Measurement = z.object({
  accountKey: z.null(),
  observedAt: z.number().int().nonnegative().nullable(),
  usage: Usage,
});
export type Measurement = z.infer<typeof Measurement>;

export const usageSourceContract = defineRpcContract({
  [LIST_RESOURCES]: { input: z.object({}), output: z.object({ resources: z.array(Resource) }) },
  [GET_RESOURCE]: {
    input: z.object({ resourceId: z.string().min(1), refresh: z.boolean() }),
    output: Measurement,
  },
});
