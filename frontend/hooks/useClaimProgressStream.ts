/**
 * What this file does: Connects the frontend to the backend's live claim progress stream (SSE).
 * Where data comes from: `POST /api/claims/adjudicate/stream` in `backend/app/api/progress_loader.py`.
 * What we do: Reads each live event (`started`, `extracted`, `math_done`, `decision_card`), checks it with Zod, and updates React state.
 * What we pass next: Exposes live progress steps, model info, and the final `decision` to `submit/page.tsx` and `DecisionCard.tsx`.
 */

"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ClaimPayoutResult,
  ClaimResultStatus,
  ClaimStreamEventSchema,
} from "@/schemas/claim";

export type AdjudicationStep =
  | "idle"
  | "started"
  | "extracted"
  | "math_done"
  | "decision_card"
  | "error";

export type StreamStatus = "idle" | "streaming" | "completed" | "error";

export interface AdjudicateStreamInput {
  raw_user_bill_text: string;
  is_appeal?: boolean;
  has_complex_dispute?: boolean;
  remaining_starting_policy_share?: string | number;
  visit_fee?: string | number;
  remaining_policy_limit?: string | number | null;
}

export interface StreamModelInfo {
  modelName: string;
  tier: "fast_small" | "smart_reasoning";
  reason: string;
  ttftMs: number;
}

export interface StreamExtractionInfo {
  claimId: string;
  lineItemCount: number;
}

export interface StreamMathSummary {
  status: ClaimResultStatus;
  totalUserBill: string;
  insurancePay: string;
  needsHumanReview: boolean;
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function parseSseBlock(rawBlock: string): string | null {
  for (const line of rawBlock.split("\n")) {
    const trimmed = line.trim();
    if (trimmed.startsWith("data:")) {
      return trimmed.slice("data:".length).trim();
    }
  }
  return null;
}

export function useClaimProgressStream() {
  const [status, setStatus] = useState<StreamStatus>("idle");
  const [currentStep, setCurrentStep] = useState<AdjudicationStep>("idle");
  const [completedSteps, setCompletedSteps] = useState<AdjudicationStep[]>([]);
  const [modelInfo, setModelInfo] = useState<StreamModelInfo | null>(null);
  const [extractionInfo, setExtractionInfo] =
    useState<StreamExtractionInfo | null>(null);
  const [mathSummary, setMathSummary] = useState<StreamMathSummary | null>(
    null
  );
  const [decision, setDecision] = useState<ClaimPayoutResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const abortControllerRef = useRef<AbortController | null>(null);

  const cancelStream = useCallback(() => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
  }, []);

  const reset = useCallback(() => {
    cancelStream();
    setStatus("idle");
    setCurrentStep("idle");
    setCompletedSteps([]);
    setModelInfo(null);
    setExtractionInfo(null);
    setMathSummary(null);
    setDecision(null);
    setError(null);
  }, [cancelStream]);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const startStream = useCallback(
    async (input: AdjudicateStreamInput) => {
      cancelStream();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setStatus("streaming");
      setCurrentStep("idle");
      setCompletedSteps([]);
      setModelInfo(null);
      setExtractionInfo(null);
      setMathSummary(null);
      setDecision(null);
      setError(null);

      try {
        const response = await fetch(
          `${API_BASE_URL}/api/claims/adjudicate/stream`,
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Accept: "text/event-stream",
            },
            body: JSON.stringify(input),
            signal: controller.signal,
          }
        );

        if (!response.ok || !response.body) {
          throw new Error(
            `Adjudication stream failed (${response.status} ${response.statusText}).`
          );
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const blocks = buffer.split("\n\n");
          buffer = blocks.pop() ?? "";

          for (const rawBlock of blocks) {
            const dataPayload = parseSseBlock(rawBlock);
            if (!dataPayload) continue;

            const parsedJson = JSON.parse(dataPayload) as unknown;
            const validated = ClaimStreamEventSchema.safeParse(parsedJson);
            if (!validated.success) {
              throw new Error("Received invalid event payload from server.");
            }

            const event = validated.data;
            setCurrentStep(event.step);

            if (event.step === "started") {
              setModelInfo({
                modelName: event.model_name,
                tier: event.tier,
                reason: event.reason,
                ttftMs: event.ttft_ms,
              });
              setCompletedSteps((prev) =>
                prev.includes("started") ? prev : [...prev, "started"]
              );
            } else if (event.step === "extracted") {
              setExtractionInfo({
                claimId: event.claim_id,
                lineItemCount: event.line_item_count,
              });
              setCompletedSteps((prev) =>
                prev.includes("extracted") ? prev : [...prev, "extracted"]
              );
            } else if (event.step === "math_done") {
              setMathSummary({
                status: event.status,
                totalUserBill: event.total_user_bill,
                insurancePay: event.insurance_pay,
                needsHumanReview: event.needs_human_review,
              });
              setCompletedSteps((prev) =>
                prev.includes("math_done") ? prev : [...prev, "math_done"]
              );
            } else if (event.step === "decision_card") {
              setDecision(event.result);
              setCompletedSteps((prev) =>
                prev.includes("decision_card")
                  ? prev
                  : [...prev, "decision_card"]
              );
              setStatus("completed");
            } else if (event.step === "error") {
              setError(event.detail);
              setStatus("error");
              return;
            }
          }
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          setStatus("idle");
          return;
        }
        const message =
          err instanceof Error ? err.message : "Unexpected streaming error.";
        setError(message);
        setCurrentStep("error");
        setStatus("error");
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
        }
      }
    },
    [cancelStream]
  );

  return {
    status,
    currentStep,
    completedSteps,
    modelInfo,
    extractionInfo,
    mathSummary,
    decision,
    error,
    startStream,
    cancelStream,
    reset,
  };
}
