import { describe, it, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { GET as downloadRoute } from '@/app/api/download/route';
import { GET as statsRoute } from '@/app/api/stats/route';
import { siteConfig } from '@/config/site';

describe('Notch Public Release & Distribution System', () => {
  const originalEnv = { ...process.env };
  const originalFetch = globalThis.fetch;
  const fakeAssetStatus = (status: number) => {
    globalThis.fetch = (async () => new Response(null, { status })) as typeof fetch;
  };

  beforeEach(() => {
    process.env = { ...originalEnv };
    fakeAssetStatus(302); // GitHub redirects to storage when the asset exists
  });

  afterEach(() => {
    process.env = { ...originalEnv };
    globalThis.fetch = originalFetch;
  });

  it('1b. /api/download falls back to the release page when the installer is missing', async () => {
    delete process.env.NOTCH_DOWNLOAD_URL;
    fakeAssetStatus(404);

    const response = await downloadRoute();
    assert.equal(response.status, 307);
    assert.equal(
      response.headers.get('location'),
      'https://github.com/akshitvudutha/digital-wellbeing/releases/tag/v3.8.0'
    );
  });

  it('1c. /api/download still serves the direct link if the existence check fails', async () => {
    delete process.env.NOTCH_DOWNLOAD_URL;
    globalThis.fetch = (async () => { throw new Error('offline'); }) as typeof fetch;

    const response = await downloadRoute();
    assert.equal(
      response.headers.get('location'),
      'https://github.com/akshitvudutha/digital-wellbeing/releases/download/v3.8.0/NotchSetup-3.8.0.exe'
    );
  });

  it('1. /api/download redirects to default GitHub release URL with HTTP 307', async () => {
    delete process.env.NOTCH_DOWNLOAD_URL;

    const response = await downloadRoute();
    assert.equal(response.status, 307);
    assert.equal(
      response.headers.get('location'),
      'https://github.com/akshitvudutha/digital-wellbeing/releases/download/v3.8.0/NotchSetup-3.8.0.exe'
    );
  });

  it('2. /api/download respects NOTCH_DOWNLOAD_URL environment variable override', async () => {
    process.env.NOTCH_DOWNLOAD_URL = 'https://custom-cdn.example.com/NotchSetup-3.8.0.exe';

    const response = await downloadRoute();
    assert.equal(response.status, 307);
    assert.equal(
      response.headers.get('location'),
      'https://custom-cdn.example.com/NotchSetup-3.8.0.exe'
    );
  });

  it('3. /api/stats returns accurate project metadata and Public Release stage', async () => {
    const response = await statsRoute();
    assert.equal(response.status, 200);

    const data = await response.json();
    assert.equal(data.project, 'Notch — Digital Wellbeing for Windows');
    assert.equal(data.version, '3.8.0');
    assert.equal(data.stagedVersion, '3.8.0');
    assert.equal(data.stage, 'Public Release');
    assert.equal(
      data.architecture,
      'Local activity storage, no cloud sync, 100% offline, zero telemetry'
    );
  });

  it('4. siteConfig is aligned with Public Release v3.8.0 and staged v3.8.0', () => {
    assert.equal(siteConfig.name, 'Notch');
    assert.equal(siteConfig.version, '3.8.0');
    assert.equal(siteConfig.stagedVersion, '3.8.0');
    assert.equal(siteConfig.stage, 'Public Release');
    assert.equal(
      siteConfig.links.releases,
      'https://github.com/akshitvudutha/digital-wellbeing/releases'
    );
  });

  it('5. Public download operates independently without external database or email dependencies', async () => {
    const response = await downloadRoute();
    assert.equal(response.status, 307);
    assert.equal(
      response.headers.get('location'),
      'https://github.com/akshitvudutha/digital-wellbeing/releases/download/v3.8.0/NotchSetup-3.8.0.exe'
    );
  });
});
