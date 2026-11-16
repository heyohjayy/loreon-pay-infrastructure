/**
 * Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
 * SPDX-License-Identifier: MIT-0
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy of this
 * software and associated documentation files (the "Software"), to deal in the Software
 * without restriction, including without limitation the rights to use, copy, modify,
 * merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
 * permit persons to whom the Software is furnished to do so.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
 * INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A
 * PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
 * HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
 * OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
 * SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
 */

import { readFileSync } from 'node:fs';

// The CSI driver mounts the Redis password as a file. Keep supporting an
// existing complete URL for local Docker Compose and other deployments.
export function redisUrlWithPasswordFile(url: string, path?: string): string {
  if (!path || !url) {
    return url;
  }

  const password = readFileSync(path, 'utf8');
  if (!password) {
    throw new Error('The Redis password file is empty');
  }

  let endpoint: URL;
  try {
    endpoint = new URL(url);
  } catch {
    throw new Error('The Redis URL is invalid');
  }
  if (!['redis:', 'rediss:'].includes(endpoint.protocol) || !endpoint.hostname) {
    throw new Error('The Redis URL must use redis:// or rediss://');
  }
  if (endpoint.password) {
    throw new Error('Use either a Redis URL password or a password file');
  }
  endpoint.password = password;
  return endpoint.toString();
}

export default () => ({
  persistence: {
    provider: process.env.LOREONPAY_CHECKOUT_PERSISTENCE_PROVIDER || 'in-memory',
    redis: {
      url: redisUrlWithPasswordFile(
        process.env.LOREONPAY_CHECKOUT_PERSISTENCE_REDIS_URL || '',
        process.env.LOREONPAY_CHECKOUT_PERSISTENCE_REDIS_PASSWORD_FILE,
      ),
      reader: {
        url: redisUrlWithPasswordFile(
          process.env.LOREONPAY_CHECKOUT_PERSISTENCE_REDIS_READER_URL || '',
          process.env.LOREONPAY_CHECKOUT_PERSISTENCE_REDIS_PASSWORD_FILE,
        ),
      },
    },
  },
  endpoints: {
    orders: process.env.LOREONPAY_CHECKOUT_ENDPOINTS_ORDERS || '',
  },
  shipping: {
    prefix: process.env.LOREONPAY_CHECKOUT_SHIPPING_NAME_PREFIX || '',
  },
});
