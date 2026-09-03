# Pagination

TaskFlow API uses cursor-based pagination for all list endpoints (`GET /v1/tasks`, `GET /v1/projects`, `GET /v1/users`, etc.).

## Request Parameters

- `limit`: number of items to return, default 20, maximum 100.
- `cursor`: an opaque string identifying the position to resume from. Omit on the first request.

## Response Shape

List responses are wrapped in an envelope:

```json
{
  "data": [...],
  "has_more": true,
  "next_cursor": "eyJpZCI6MTIzfQ=="
}
```

To fetch the next page, pass `next_cursor` from the previous response as the `cursor` parameter on your next request. When `has_more` is `false`, `next_cursor` will be `null` and there are no further pages.

## Important Notes

- Cursors are only valid for 24 hours after being issued. Using an expired cursor returns a `400 Bad Request` with error code `expired_cursor`.
- Do not attempt to construct cursors manually or infer meaning from their contents — the format is an internal implementation detail and may change without notice.
- Unlike offset-based pagination, cursor-based pagination remains stable even if items are added or removed from the underlying list while you are paginating through it, so you won't see duplicate or skipped items due to concurrent writes.
