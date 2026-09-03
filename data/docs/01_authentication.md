# Authentication

TaskFlow API uses API keys to authenticate requests. You can view and manage your API keys in the Dashboard under Settings > API Keys.

## API Key Format

All API keys are prefixed with `tf_live_` for production keys or `tf_test_` for test-mode keys. Test-mode keys only work against sandbox data and never affect production resources.

## Making Authenticated Requests

Include your API key in the `Authorization` header of every request, using the Bearer scheme:

```
Authorization: Bearer tf_live_51H8x9K2mN...
```

Requests without a valid API key return a `401 Unauthorized` response with the error code `missing_api_key` or `invalid_api_key`.

## Key Rotation

API keys do not expire automatically, but we recommend rotating them every 90 days. You can have up to 5 active keys per workspace at once, which allows you to rotate a key without downtime: generate a new key, update your integration, then revoke the old key.

## Scopes

Each API key has one of three scopes:

- `read_only`: Can perform GET requests only.
- `read_write`: Can perform GET, POST, PATCH, and DELETE requests on tasks and projects, but not on workspace settings or billing.
- `admin`: Full access, including workspace settings, billing, and user management.

Attempting an action outside your key's scope returns a `403 Forbidden` response with the error code `insufficient_scope`.

## OAuth 2.0 (for third-party apps)

If you're building a public integration that acts on behalf of TaskFlow users, use OAuth 2.0 instead of API keys. TaskFlow supports the Authorization Code flow with PKCE. Access tokens issued via OAuth expire after 1 hour and must be refreshed using the `refresh_token` grant type. Refresh tokens are valid for 30 days from last use.
