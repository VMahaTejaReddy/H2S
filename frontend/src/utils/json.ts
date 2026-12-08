/** Parse a JSON-encoded string array safely without throwing on malformed payloads. */
export function parseStringArray(raw: string): string[] {
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string") : [];
  } catch {
    return [];
  }
}

/** Validate external Google Maps deep-link URLs to prevent unsafe URI schemes. */
export function isSafeMapsUrl(url: string): boolean {
  return url.startsWith("https://www.google.com/maps/");
}
