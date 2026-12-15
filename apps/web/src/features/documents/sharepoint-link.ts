/** Client-side HTTPS SharePoint URL check (mirrors API sanitize rules). */
export function isValidHttpsSharepointUrl(url: string | null | undefined): boolean {
  if (!url?.trim()) return false;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "https:" && Boolean(parsed.host);
  } catch {
    return false;
  }
}
