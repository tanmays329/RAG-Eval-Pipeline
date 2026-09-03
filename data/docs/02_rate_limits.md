# Rate Limits

TaskFlow API enforces rate limits per API key to ensure fair usage across all customers.

## Default Limits

- **Standard plan**: 100 requests per minute, burst up to 150.
- **Pro plan**: 500 requests per minute, burst up to 750.
- **Enterprise plan**: Custom limits negotiated with your account manager, typically starting at 2,000 requests per minute.

Rate limits are calculated using a sliding 60-second window, not a fixed calendar minute.

## Rate Limit Headers

Every API response includes headers describing your current rate limit status:

- `X-RateLimit-Limit`: the maximum number of requests allowed in the current window.
- `X-RateLimit-Remaining`: the number of requests remaining in the current window.
- `X-RateLimit-Reset`: a Unix timestamp indicating when the window resets.

## Exceeding the Limit

When you exceed your rate limit, the API returns a `429 Too Many Requests` status with the error code `rate_limit_exceeded`. The response body includes a `retry_after` field indicating how many seconds to wait before retrying.

We strongly recommend implementing exponential backoff with jitter when handling 429 responses, rather than retrying immediately.

## Bulk Operations Exception

The bulk endpoints (`/v1/tasks/bulk`, `/v1/projects/bulk`) count as a single request against your rate limit regardless of how many items are included in the batch, up to a maximum of 500 items per bulk request. This makes bulk endpoints significantly more efficient for large data syncs.
