import { useEffect, useState } from "react";
import { checkAvailability } from "./api";

export const readDebounce = 350;

type Availability = "checking" | "available" | "taken" | "unknown";

export function useNameAvailability(code: string | null): Availability | null {
  const [result, setResult] = useState<{ code: string; status: Availability }>();

  useEffect(() => {
    setResult(undefined);
    if (code === null) return;

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const reply = await checkAvailability(code, controller.signal);
        if (controller.signal.aborted) return;
        if (reply.code !== code) {
          setResult({ code, status: "unknown" });
          return;
        }
        setResult({ code, status: reply.available ? "available" : "taken" });
      } catch {
        if (!controller.signal.aborted) setResult({ code, status: "unknown" });
      }
    }, readDebounce);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [code]);

  if (code === null) return null;
  return result?.code === code ? result.status : "checking";
}
