# Tasks Endpoint

The Tasks endpoint lets you create, retrieve, update, and delete tasks within a project.

## Create a Task

`POST /v1/tasks`

Required fields: `project_id`, `title`.
Optional fields: `description`, `assignee_id`, `due_date` (ISO 8601 format), `priority` (one of `low`, `medium`, `high`, `urgent`; defaults to `medium`), `labels` (array of strings, max 10 labels per task).

A successful request returns a `201 Created` response with the full task object, including a server-generated `id` and `created_at` timestamp.

## Retrieve a Task

`GET /v1/tasks/{task_id}`

Returns the task object. If the task does not exist or has been deleted, returns `404 Not Found`.

## List Tasks

`GET /v1/tasks`

Supports filtering via query parameters: `project_id`, `assignee_id`, `status` (`open`, `in_progress`, `done`, `archived`), and `priority`. Results are paginated; see the Pagination doc for details. By default, results are sorted by `created_at` descending, but you can override this with the `sort` query parameter (e.g. `sort=due_date:asc`).

## Update a Task

`PATCH /v1/tasks/{task_id}`

Accepts any subset of the fields available on creation, plus `status`. Only the fields included in the request body are modified; omitted fields retain their current value. Updating `status` to `done` automatically sets a `completed_at` timestamp; changing it away from `done` clears that timestamp.

## Delete a Task

`DELETE /v1/tasks/{task_id}`

Soft-deletes the task by default — it is excluded from list results but not permanently removed for 30 days, during which it can be restored via the `/v1/tasks/{task_id}/restore` endpoint. To permanently delete immediately, pass `?permanent=true`. Permanent deletion cannot be undone.

## Subtasks

Tasks can have subtasks, up to 3 levels of nesting deep. Create a subtask by including a `parent_task_id` field when creating a task. Deleting a parent task also soft-deletes all of its subtasks.
