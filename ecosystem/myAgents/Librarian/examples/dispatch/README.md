# Dispatch example

The worker requests research questions in batches.

## Run allowance

A worker may ask for at most three questions per batch. Never spend more than the available allowance. A budget of zero disables research.

## Error handling

Negative counts raise ValueError. The caller holds the queue lock while reserving questions.
