import { clsx, type ClassValue } from "clsx";
export function cn(...inputs: ClassValue[]) { return clsx(inputs); }
export function jsonError(code: string, message: string, status = 400) {
  return Response.json({ error: { code, message } }, { status });
}
