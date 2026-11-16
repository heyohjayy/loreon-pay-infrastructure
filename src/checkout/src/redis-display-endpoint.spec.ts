import { redisDisplayEndpoint } from './redis-display-endpoint';

// Check that the topology display helper removes credentials from a Redis URL.
describe('redisDisplayEndpoint', () => {
  it('shows only the host and port from a credential-bearing URL', () => {
    expect(
      redisDisplayEndpoint('redis://user:secret@redis.example:6379/0?token=secret'),
    ).toBe('redis.example:6379');
  });

  it('never echoes an invalid or non-Redis URL', () => {
    expect(redisDisplayEndpoint('not-a-url-secret')).toBe('Configured');
    expect(redisDisplayEndpoint('https://user:secret@example.com')).toBe('Configured');
    expect(redisDisplayEndpoint('')).toBe('N/A');
  });
});
