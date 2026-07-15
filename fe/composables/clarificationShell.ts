import type { ChatMessage } from "@agent-flow/shared-ui";

export function shouldKeepClarificationShell(
  msg: ChatMessage | undefined,
  awaitingClarification: boolean,
): boolean {
  return (
    awaitingClarification ||
    (msg?.role === "assistant" &&
      !!msg.clarification &&
      !msg.content &&
      !msg.thinking)
  );
}

export function shouldPopEmptyAssistantShell(
  msg: ChatMessage | undefined,
  awaitingClarification: boolean,
): boolean {
  return (
    msg?.role === "assistant" &&
    !msg.content &&
    !msg.thinking &&
    !shouldKeepClarificationShell(msg, awaitingClarification)
  );
}
