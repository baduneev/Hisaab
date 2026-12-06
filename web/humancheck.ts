import { api } from './api';

/*
 * Hisaab's invisible bot check (see api/challenge.py). The browser solves a small
 * proof-of-work puzzle: find a nonce so SHA-256(challenge:nonce) starts with N zero bits.
 * People never see it; scripts that hammer the sign-in form pay for every attempt.
 */
type Challenge = { challenge: string; bits: number; expires_in: number };

const encoder = new TextEncoder();

function zeroBits(digest: ArrayBuffer): number {
  const bytes = new Uint8Array(digest);
  let bits = 0;
  for (const byte of bytes) {
    if (byte === 0) { bits += 8; continue; }
    return bits + Math.clz32(byte) - 24;
  }
  return bits;
}

async function solve({ challenge, bits }: Challenge): Promise<string> {
  const batch = 512;
  for (let start = 0; ; start += batch) {
    const digests = await Promise.all(Array.from({ length: batch }, (_, i) => crypto.subtle.digest('SHA-256', encoder.encode(`${challenge}:${start + i}`))));
    const hit = digests.findIndex(d => zeroBits(d) >= bits);
    if (hit >= 0) return `${challenge}:${start + hit}`;
  }
}

let pending: Promise<{ proof: string; at: number }> | null = null;

/** Start solving early (on page load) so the proof is usually ready before the user submits. */
export function prepareHumanCheck() {
  if (!pending) {
    pending = api<Challenge>('/auth/challenge').then(async c => ({ proof: c.bits ? await solve(c) : '', at: Date.now() }));
    pending.catch(() => { pending = null; });
  }
  return pending;
}

/** Headers for one sign-in, sign-up or reset request. Each proof is single-use. */
export async function humanCheckHeaders(): Promise<Record<string, string>> {
  let ready = await prepareHumanCheck().catch(() => null);
  pending = null;
  if (!ready || Date.now() - ready.at > 240_000) ready = await prepareHumanCheck().catch(() => null);
  pending = null;
  prepareHumanCheck(); // solve the next one in the background, for a retry
  return ready?.proof ? { 'X-Hisaab-Proof': ready.proof } : {};
}
