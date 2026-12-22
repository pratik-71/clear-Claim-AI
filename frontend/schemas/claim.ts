import { z } from "zod";

const CPT_CODE_PATTERN = /^\d{4}[0-9A-Z]$/;
const ISO_DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Backend Decimal fields serialize as numbers or numeric strings in JSON.
 */
const nonNegativeMoney = z.coerce
  .number()
  .finite()
  .min(0, "Amount cannot be negative");

const positiveMoney = z.coerce
  .number()
  .finite()
  .positive("Amount must be greater than 0");

const isoDateString = z
  .string()
  .trim()
  .regex(ISO_DATE_PATTERN, "Expected YYYY-MM-DD date format");

export const PatientMetadataSchema = z
  .object({
    member_id: z.string().trim().min(1).max(64),
    policy_id: z.string().trim().min(1).max(64),
    policy_effective_date: isoDateString,
    policy_expiration_date: isoDateString,
  })
  .refine(
    (data) => data.policy_expiration_date >= data.policy_effective_date,
    {
      message:
        "policy_expiration_date cannot be earlier than policy_effective_date.",
      path: ["policy_expiration_date"],
    }
  );

export const ClaimLineItemSchema = z.object({
  cpt_code: z
    .string()
    .trim()
    .transform((val) => val.toUpperCase())
    .refine((val) => CPT_CODE_PATTERN.test(val), {
      message: "Invalid CPT code. Expected 5 characters (e.g., 99214).",
    }),
  description: z.string().trim().min(1).max(255),
  service_date: isoDateString,
  units: z.number().int().min(1).default(1),
  billed_amount: positiveMoney,
});

export const ExtractedClaimPacketSchema = z.object({
  claim_id: z.string().trim().min(1).max(64),
  patient: PatientMetadataSchema,
  provider_name: z.string().trim().min(1).max(200),
  line_items: z.array(ClaimLineItemSchema).min(1),
  is_appeal: z.boolean().default(false),
  notes: z.string().trim().max(2000).nullable().optional(),
});

export const PolicyDataExtractSchema = z.object({
  policy_id: z.string().trim().min(1).max(64),
  page_number: z.number().int().min(1),
  section_title: z.string().trim().min(1).max(255),
  rule_text: z.string().trim().min(1).max(1000),
});

export const ClaimResultStatusSchema = z.enum([
  "approved",
  "denied",
  "needs_human_review",
  "blocked_suspicious",
]);

export const ClaimPayoutResultSchema = z
  .object({
    claim_id: z.string().trim().min(1).max(64),
    status: ClaimResultStatusSchema,
    total_user_bill: nonNegativeMoney,
    starting_policy_share: nonNegativeMoney,
    visit_fee: nonNegativeMoney.default(0),
    insurance_pay: nonNegativeMoney,
    needs_human_review: z.boolean().default(false),
    checks_done: z.array(z.string().trim().min(1)).min(1),
    matched_policy_rules: z.array(PolicyDataExtractSchema).default([]),
  })
  .refine((data) => data.starting_policy_share <= data.total_user_bill, {
    message: "starting_policy_share cannot exceed total_user_bill.",
    path: ["starting_policy_share"],
  })
  .refine((data) => data.insurance_pay <= data.total_user_bill, {
    message: "insurance_pay cannot exceed total_user_bill.",
    path: ["insurance_pay"],
  });

export const ClaimStreamEventSchema = z.discriminatedUnion("step", [
  z.object({
    step: z.literal("started"),
    model_name: z.string().trim().min(1),
    tier: z.enum(["fast_small", "smart_reasoning"]),
    reason: z.string().trim().min(1),
    ttft_ms: z.number().nonnegative(),
  }),
  z.object({
    step: z.literal("extracted"),
    claim_id: z.string().trim().min(1),
    line_item_count: z.number().int().min(1),
  }),
  z.object({
    step: z.literal("math_done"),
    status: ClaimResultStatusSchema,
    total_user_bill: z.string().trim().min(1),
    insurance_pay: z.string().trim().min(1),
    needs_human_review: z.boolean(),
  }),
  z.object({
    step: z.literal("decision_card"),
    total_duration_ms: z.number().nonnegative().optional(),
    result: ClaimPayoutResultSchema,
  }),
  z.object({
    step: z.literal("error"),
    detail: z.string().trim().min(1),
  }),
]);

export type PatientMetadata = z.infer<typeof PatientMetadataSchema>;
export type ClaimLineItem = z.infer<typeof ClaimLineItemSchema>;
export type ExtractedClaimPacket = z.infer<typeof ExtractedClaimPacketSchema>;
export type PolicyDataExtract = z.infer<typeof PolicyDataExtractSchema>;
export type ClaimResultStatus = z.infer<typeof ClaimResultStatusSchema>;
export type ClaimPayoutResult = z.infer<typeof ClaimPayoutResultSchema>;
export type ClaimStreamEvent = z.infer<typeof ClaimStreamEventSchema>;
