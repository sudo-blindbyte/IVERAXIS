export function GET() {
  const email = process.env.NEXT_PUBLIC_SECURITY_EMAIL || 'security@iveraxis.com';
  const site = (process.env.FRONTEND_URL || 'https://iveraxis.com').replace(/\/$/, '');
  const body = [
    `Contact: mailto:${email}`,
    `Policy: ${site}/responsible-disclosure`,
    `Preferred-Languages: en`,
    `Expires: 2027-12-31T23:59:59.000Z`,
  ].join('\n') + '\n';
  return new Response(body, { headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}
