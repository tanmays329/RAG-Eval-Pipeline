# Webhooks

Webhooks let you receive real-time notifications when events happen in a TaskFlow workspace, instead of polling the API.

## Setting Up a Webhook

Create a webhook endpoint by sending `POST /v1/webhooks` with a `url` (must be HTTPS) and an `events` array listing the event types you want to subscribe to. TaskFlow supports up to 15 webhook endpoints per workspace.

## Available Events

Common event types include `task.created`, `task.updated`, `task.deleted`, `task.completed`, `project.created`, `project.archived`, and `comment.created`. The full list is available in the Dashboard's webhook configuration screen.

## Payload Signing

Every webhook request includes an `X-TaskFlow-Signature` header, computed as an HMAC-SHA256 hash of the raw request body using your webhook signing secret (visible in the Dashboard when you create the endpoint). You should verify this signature before processing the payload to confirm the request genuinely originated from TaskFlow and was not tampered with in transit.

## Retry Behavior

If your endpoint does not respond with a `2xx` status within 10 seconds, TaskFlow considers the delivery failed and retries with exponential backoff: after 1 minute, 5 minutes, 30 minutes, 2 hours, and finally 12 hours. After 5 failed attempts, the webhook is automatically disabled and you'll receive an email notification. Disabled webhooks must be manually re-enabled from the Dashboard.

## Ordering

Webhook events are not guaranteed to arrive in the order they occurred, especially during retries. If ordering matters for your integration, use the `occurred_at` timestamp included in every event payload to reorder events on your end rather than relying on delivery order.
