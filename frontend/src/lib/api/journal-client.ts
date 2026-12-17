import { isRecord } from "@/components/planner/planner-model";
import { safeRequestId } from "@/components/generation/planning";

export class JournalRequestError extends Error {
  constructor(public status: number, public code: string, public requestId?: string) {
    super(code);
  }
}

export async function journalRequest<T>(path: `/api/bff/${string}`, options: RequestInit = {}, expectedStatus = 200): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.method && options.method !== "GET") headers.set("x-requested-with", "SmartItinerary");
  if (typeof options.body === "string") headers.set("content-type", "application/json");
  // Requests stay on the existing same-origin BFF. Cookies are handled by the browser.
  const response = await fetch(path, { ...options, headers, cache: "no-store", credentials: "same-origin" });
  if (response.status === 204 && expectedStatus === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (response.status !== expectedStatus || data === null) {
    const error = isRecord(data) && isRecord(data.error) ? data.error : {};
    const code = typeof error.code === "string" && /^[a-z0-9_]{1,80}$/.test(error.code) ? error.code : "unexpected_response";
    throw new JournalRequestError(response.status, code,
      safeRequestId(response.headers.get("x-request-id")) ?? (isRecord(data) ? safeRequestId(data.request_id) : undefined));
  }
  return data as T;
}

export function recoveryMessage(error: unknown) {
  if (!(error instanceof JournalRequestError)) return "The local service could not be reached. Check the connection and try again.";
  if (error.code === "gallery_key_unavailable" || error.code === "gallery_access_denied")
    return "This gallery requires its original authorized browser session. A replacement gallery has not been created.";
  if (error.code.startsWith("gallery_vault") || error.code === "bff_vault_secret_missing")
    return "The local gallery credential store is unavailable. Check the local configuration before trying again.";
  if (error.code === "bff_itinerary_key_missing")
    return "Trip history access is not configured on the local server.";
  if (error.status === 401 || error.status === 403) return "This local session does not have access.";
  if (error.status === 404) return "This trip, gallery or photograph could not be found.";
  if (error.status === 409) return "The request conflicts with existing data. The gallery may already be at capacity.";
  if (error.status === 413) return "The request exceeded the local service’s size limit.";
  if (error.status === 415 || error.status === 422) return "The local service rejected this request. Check the selected photograph or trip details.";
  if (error.status === 504) return "The request timed out. Check the gallery or trip before repeating the action.";
  return "The local service could not confirm this action. Please try again when it is available.";
}
