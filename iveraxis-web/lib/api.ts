export type Result<T = Record<string, string>> = { ok: boolean; status: number; data: T; error: string };

export async function api<T = Record<string, string>>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<Result<T>> {
  try {
    const r = await fetch('/api' + path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
    });
    const data = await r.json().catch(() => ({}));
    const d = (data as { detail?: unknown }).detail;
    const first = Array.isArray(d) ? (d[0] as { msg?: string })?.msg : undefined;
    const error = r.ok ? '' : typeof d === 'string' ? d : first ? first.replace(/^Value error, /, '') : 'Check the details you entered and try again.';
    return { ok: r.ok, status: r.status, data: data as T, error };
  } catch {
    return { ok: false, status: 0, data: {} as T, error: 'Cannot reach the server. Make sure the backend is running.' };
  }
}

export type Me = {
  id: string;
  name: string;
  email: string;
  org: string | null;
  org_id: string | null;
  plan: string;
  role: string | null;
  totp_enabled: boolean;
  is_superadmin: boolean;
};
