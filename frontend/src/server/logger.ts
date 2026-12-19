/**
 * Structured, secret-redacting server logger for BFF operations.
 * Never logs request bodies, query strings, itinerary instructions, or access keys.
 */

export interface BffLogEvent {
  event: string;
  request_id: string;
  method: string;
  route: string;
  status: number;
  duration_ms: number;
  outcome?: string;
  code?: string;
  reason?: string;
}

const SENSITIVE_PATTERNS = [
  /x-itinerary-key\s*[:=]\s*\S+/gi,
  /x-gallery-key\s*[:=]\s*\S+/gi,
  /bearer\s+\S+/gi,
  /AIza[0-9A-Za-z_-]{10,}/g,
];

export function redactSensitiveText(
  input: string,
  knownSecrets: ReadonlyArray<string | null | undefined> = [],
): string {
  let output = input;
  for (const secret of knownSecrets) {
    if (secret && secret.length >= 4) {
      output = output.split(secret).join("[REDACTED]");
    }
  }
  for (const pattern of SENSITIVE_PATTERNS) {
    output = output.replace(pattern, "[REDACTED]");
  }
  return output;
}

export function logBffEvent(entry: BffLogEvent): void {
  if (process.env.NODE_ENV === "test") {
    return;
  }
  console.info(JSON.stringify(entry));
}
