/**
 * Lightweight Supabase REST / Storage client helper for browser-safe publishable key usage.
 * All privileged admin operations and secret keys stay strictly on the FastAPI backend.
 */
export function getSupabasePublicConfig() {
  return {
    url: (process.env.NEXT_PUBLIC_SUPABASE_URL || '').replace(/\/+$/, ''),
    publishableKey: process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || '',
  };
}

export function isSupabasePublicConfigured(): boolean {
  const { url, publishableKey } = getSupabasePublicConfig();
  return Boolean(url && publishableKey);
}
