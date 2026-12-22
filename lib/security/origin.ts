export type OriginValidationResult =
  | { ok: true }
  | { ok: false; code: "FORBIDDEN_ORIGIN" | "ORIGIN_REQUIRED"; message: string };

function isProductionEnv(): boolean {
  return process.env.ENVIRONMENT === "production" || process.env.NODE_ENV === "production";
}

export function getTrustedOrigins(): Set<string> {
  const origins = new Set<string>();
  const rawList = [
    process.env.ALLOWED_ORIGINS || "",
    process.env.NEXT_PUBLIC_APP_URL || (!isProductionEnv() ? "http://localhost:3000" : ""),
  ]
    .join(",")
    .split(",");

  for (const item of rawList) {
    const trimmed = item.trim();
    if (!trimmed) continue;
    try {
      origins.add(new URL(trimmed).origin);
    } catch {
      // Ignore malformed env entries
    }
  }
  return origins;
}

export function validateTrustedOrigin(request: Request): OriginValidationResult {
  const trusted = getTrustedOrigins();
  const originHeader = request.headers.get("origin");
  const refererHeader = request.headers.get("referer");
  const fetchSite = request.headers.get("sec-fetch-site");

  if (originHeader !== null) {
    try {
      const parsedOrigin = new URL(originHeader).origin;
      if (trusted.has(parsedOrigin)) {
        return { ok: true };
      }
      return {
        ok: false,
        code: "FORBIDDEN_ORIGIN",
        message: "Request origin is not permitted.",
      };
    } catch {
      return {
        ok: false,
        code: "FORBIDDEN_ORIGIN",
        message: "Malformed Origin header.",
      };
    }
  }

  if (fetchSite === "cross-site") {
    return {
      ok: false,
      code: "FORBIDDEN_ORIGIN",
      message: "Cross-site requests without a trusted origin are rejected.",
    };
  }

  if (refererHeader !== null) {
    try {
      const parsedReferer = new URL(refererHeader).origin;
      if (trusted.has(parsedReferer)) {
        return { ok: true };
      }
      return {
        ok: false,
        code: "FORBIDDEN_ORIGIN",
        message: "Request referer origin is not permitted.",
      };
    } catch {
      return {
        ok: false,
        code: "FORBIDDEN_ORIGIN",
        message: "Malformed Referer header.",
      };
    }
  }

  if (isProductionEnv() && fetchSite !== "same-origin") {
    return {
      ok: false,
      code: "ORIGIN_REQUIRED",
      message: "Origin header is required for state-changing requests.",
    };
  }

  return { ok: true };
}
