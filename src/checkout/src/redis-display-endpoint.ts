/** Return only the Redis host and port, never credentials or URL parameters. */
export function redisDisplayEndpoint(value: unknown): string {
  if (typeof value !== 'string' || value.length === 0) {
    return 'N/A';
  }

  try {
    const endpoint = new URL(value);
    if (
      !['redis:', 'rediss:'].includes(endpoint.protocol) ||
      !endpoint.hostname
    ) {
      return 'Configured';
    }
    return endpoint.host;
  } catch {
    // Invalid input must not be returned: it could still contain a password.
    return 'Configured';
  }
}
