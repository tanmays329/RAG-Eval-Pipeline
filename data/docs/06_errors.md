# Errors

TaskFlow API uses conventional HTTP status codes to indicate success or failure, and returns a JSON body with additional detail on errors.

## Error Response Shape

```json
{
  "error": {
    "code": "invalid_field",
    "message": "The field 'due_date' must be a valid ISO 8601 date.",
    "field": "due_date"
  }
}
```

## Common Status Codes

- `400 Bad Request`: The request was malformed, e.g. invalid JSON or a field that failed validation. Check the `error.field` property to identify which field caused the problem.
- `401 Unauthorized`: Authentication failed. Usually means a missing, malformed, or revoked API key.
- `403 Forbidden`: You are authenticated, but your API key's scope does not permit this action.
- `404 Not Found`: The requested resource does not exist, or you do not have access to it. TaskFlow intentionally returns 404 rather than 403 for resources outside your workspace, to avoid leaking information about their existence.
- `409 Conflict`: The request conflicts with the current state of the resource, e.g. trying to create a project with a slug that's already taken.
- `422 Unprocessable Entity`: The request was well-formed but semantically invalid, e.g. setting a task's `due_date` before its `start_date`.
- `429 Too Many Requests`: Rate limit exceeded. See the Rate Limits doc.
- `500 Internal Server Error`: Something went wrong on TaskFlow's end. These are logged automatically and our team is alerted; if it persists, contact support with the `request_id` from the response headers.

## Idempotency

For `POST` requests that create resources, you can supply an `Idempotency-Key` header with a unique value. If a request with the same idempotency key is received again within 24 hours, TaskFlow returns the original response instead of creating a duplicate resource. This is useful for safely retrying requests after network timeouts.
