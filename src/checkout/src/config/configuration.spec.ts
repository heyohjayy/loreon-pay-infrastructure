import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { redisUrlWithPasswordFile } from './configuration';
import { redisDisplayEndpoint } from '../redis-display-endpoint';

// Exercise mounted password files without connecting to a Redis server.
describe('redisUrlWithPasswordFile', () => {
  let directory: string;
  let passwordFile: string;

  beforeEach(() => {
    // Use a temporary sample password; no project credentials are involved.
    directory = mkdtempSync(join(tmpdir(), 'checkout-secret-test-'));
    passwordFile = join(directory, 'password');
    writeFileSync(passwordFile, 'test@password');
  });

  afterEach(() => rmSync(directory, { recursive: true, force: true }));

  it('reads the mounted password and keeps it out of the display endpoint', () => {
    const url = redisUrlWithPasswordFile('redis://checkout-redis:6379', passwordFile);
    expect(new URL(url).password).toBe('test%40password');
    expect(redisDisplayEndpoint(url)).toBe('checkout-redis:6379');
  });

  it('keeps a local URL when no password file is configured', () => {
    expect(redisUrlWithPasswordFile('redis://localhost:6379')).toBe('redis://localhost:6379');
  });

  it('rejects conflicting credentials, invalid URLs, and empty password files', () => {
    expect(() => redisUrlWithPasswordFile('redis://:old@redis:6379', passwordFile)).toThrow();
    expect(() => redisUrlWithPasswordFile('not-a-url', passwordFile)).toThrow();
    writeFileSync(passwordFile, '');
    expect(() => redisUrlWithPasswordFile('redis://redis:6379', passwordFile)).toThrow();
  });
});
