import { NextResponse } from 'next/server';

export const dynamic = 'force-dynamic';

const DEFAULT_NOTCH_DOWNLOAD_URL =
  'https://github.com/akshitvudutha/digital-wellbeing/releases/download/v3.8.0/NotchSetup-3.8.0.exe';

const RELEASE_PAGE_URL =
  'https://github.com/akshitvudutha/digital-wellbeing/releases/tag/v3.8.0';

/**
 * GitHub answers a release-asset URL with a redirect (3xx) when the file exists
 * and 404 when it doesn't. If the installer isn't attached yet, send people to
 * the release page instead of a dead 404. Network trouble falls back to the
 * direct link so a slow check never blocks a working download.
 */
async function assetExists(url: string): Promise<boolean> {
  try {
    const res = await fetch(url, {
      method: 'HEAD',
      redirect: 'manual',
      signal: AbortSignal.timeout(3000),
      cache: 'no-store',
    });
    return res.status !== 404;
  } catch {
    return true;
  }
}

export async function GET() {
  const override = process.env.NOTCH_DOWNLOAD_URL?.trim();
  if (override) {
    return NextResponse.redirect(override, 307);
  }
  const target = (await assetExists(DEFAULT_NOTCH_DOWNLOAD_URL))
    ? DEFAULT_NOTCH_DOWNLOAD_URL
    : RELEASE_PAGE_URL;
  return NextResponse.redirect(target, 307);
}
