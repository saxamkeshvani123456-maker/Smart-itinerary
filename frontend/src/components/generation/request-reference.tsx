"use client";

import { editorialToast } from "@/components/ui/feedback";

export function RequestReference({ requestId }: { requestId?: string }) {
  if (!requestId) return null;
  return <div className="flex flex-wrap items-center gap-x-3 text-body-sm text-on-surface-variant">
    <span className="wrap-anywhere">Support request ID: <code>{requestId}</code></span>
    <button type="button" className="min-h-11 underline underline-offset-4" onClick={async () => {
      try {
        await navigator.clipboard.writeText(requestId);
        editorialToast.success("Request ID copied");
      } catch {
        editorialToast.info("Select and copy the request ID shown on this page.");
      }
    }}>Copy request ID</button>
  </div>;
}
